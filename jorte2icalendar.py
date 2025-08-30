"""
This script converts a CSV file containing schedule data into an iCalendar (ICS) file.

The script reads a CSV file with event details, processes the data, and generates
an ICS file that can be imported into calendar applications. It supports recurring
events, timezone handling, and reminders.

Modules:
- uuid: For generating unique identifiers for events.
- csv: For reading and parsing the CSV file.
- datetime: For handling date and time operations.
- icalendar: For creating iCalendar components.
- pytz: For timezone support.

Usage:
- Update the `CSV_FILE` and `ICS_FILE` variables with the input and output file paths.
- Run the script to generate the ICS file.

Author: 2tn
Date: 2025-08-30
"""

import uuid
import csv
from datetime import datetime, timedelta
from icalendar import Calendar, Event, Alarm, Timezone, TimezoneStandard
import pytz

CSV_FILE = "calendar.csv"
ICS_FILE = "calendar.ics"
DEFAULT_TZ = "Asia/Tokyo"


# --- VTIMEZONE ---
def create_vtimezone(tz_name):
    """
    Create a VTIMEZONE component for the given timezone name.

    Args:
        tz_name (str): The name of the timezone (e.g., "Asia/Tokyo").

    Returns:
        Timezone: An iCalendar VTIMEZONE component.
    """
    tz = pytz.timezone(tz_name)
    tz_component = Timezone()
    tz_component.add("tzid", tz_name)

    tz_standard = TimezoneStandard()
    tz_standard.add("tzname", tz_name)
    tz_standard.add("dtstart", datetime(1970, 1, 1, 0, 0, 0))
    naive_dt = datetime.now().replace(tzinfo=None)
    tz_standard.add("tzoffsetfrom", tz.utcoffset(naive_dt))
    tz_standard.add("tzoffsetto", tz.utcoffset(naive_dt))

    tz_component.add_component(tz_standard)
    return tz_component


# --- Parse RRULE ---
def parse_rrule(rrule_text):
    """
    Parse an RRULE string into a dictionary.

    Args:
        rrule_text (str): The RRULE string (e.g., "FREQ=DAILY;COUNT=5").

    Returns:
        dict: A dictionary representation of the RRULE.
    """
    rrule_dict = {}
    if not rrule_text:
        return rrule_dict
    for part in rrule_text.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "until":
            rrule_dict[key] = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(
                tzinfo=pytz.UTC
            )
        elif key == "byday":
            rrule_dict[key] = value.split(",")
        elif key == "count":
            rrule_dict[key] = int(value)
        elif key == "freq":
            rrule_dict[key] = value.lower()
        elif key == "wkst":
            rrule_dict[key] = value.upper()
        else:
            rrule_dict[key] = value
    return rrule_dict


def get_start_end_datetime(row):
    """
    Extract start and end datetime objects from a CSV row.

    Args:
        row (dict): A dictionary representing a row from the CSV file.

    Returns:
        tuple: A tuple containing:
            - dtstart (datetime or date): The start datetime or date.
            - dtend (datetime or date): The end datetime or date.
            - tz_name (str): The timezone name.
            - all_day_flag (bool): Whether the event is an all-day event.
    """
    dtstart, dtend, tz_name = None, None, None
    tz_name = row.get("event_timezone", "").strip() or DEFAULT_TZ
    tz = pytz.timezone(tz_name)

    start_date = row["dtstart"].strip()
    end_date = row.get("dtend", "").strip() or start_date
    start_time = row.get("time_start", "").strip()
    end_time = row.get("time_end", "").strip()
    if start_time == "":
        start_time = end_time

    all_day_flag = start_time == ""

    if all_day_flag:
        dtstart = datetime.strptime(start_date, "%Y/%m/%d").date()
        dtend = datetime.strptime(end_date, "%Y/%m/%d").date()
    else:
        dtstart_naive = datetime.strptime(
            f"{start_date} {start_time}", "%Y/%m/%d %H:%M"
        )
        dtstart = tz.localize(dtstart_naive)
        if end_time:
            dtend_naive = datetime.strptime(f"{end_date} {end_time}", "%Y/%m/%d %H:%M")
            dtend = tz.localize(dtend_naive)
    return dtstart, dtend, tz_name, all_day_flag


# --- Create Event ---
def create_event(row, cal, added_timezones, base_uid=None, recurrence_id=None):
    """
    Create an iCalendar event from a CSV row.

    Args:
        row (dict): A dictionary representing a row from the CSV file.
        cal (Calendar): The iCalendar object to which the event will be added.
        added_timezones (set): A set of already added timezones.
        base_uid (str, optional): The UID of the base event for recurring events.
        recurrence_id (datetime, optional): The recurrence ID for modified occurrences.

    Returns:
        Event: The created iCalendar event, or None if the event should not be added.
    """
    event = Event()
    uid = base_uid or str(uuid.uuid4())
    event.add("uid", uid)
    if recurrence_id:
        event.add("recurrence-id", recurrence_id)

    # Skip adding if title is blank (only for modifications)
    if recurrence_id and not row.get("title", "").strip():
        return None

    event.add("summary", row.get("title", ""))

    dtstart, dtend, tz_name, all_day_flag = get_start_end_datetime(row)
    event.add("dtstart", dtstart)
    if dtend:
        event.add("dtend", dtend)
    if tz_name and not all_day_flag:
        event["dtstart"].params["tzid"] = tz_name
        if dtend:
            event["dtend"].params["tzid"] = tz_name
        if tz_name not in added_timezones:
            cal.add_component(create_vtimezone(tz_name))
            added_timezones.add(tz_name)

    # Optional fields
    if row.get("content"):
        event.add("description", row["content"])
    if row.get("location"):
        event.add("location", row["location"])
    if row.get("importance", "").strip() == "1":
        event.add("priority", 1)
    if row.get("completion", "").strip() == "1":
        event.add("status", "COMPLETED")

    # Reminders
    if row.get("reminders"):
        for r in row["reminders"].split(":"):
            r = r.strip()
            if r.isdigit():
                minutes = int(r)
                alarm = Alarm()
                alarm.add("action", "DISPLAY")
                alarm.add("description", "Reminder")
                alarm.add("trigger", timedelta(minutes=-minutes))
                event.add_component(alarm)

    # Recurrence (only for base event)
    if not recurrence_id and row.get("rrule"):
        rrule_dict = parse_rrule(row["rrule"])
        if rrule_dict:
            event.add("rrule", rrule_dict)

    return event


def create_recurring_event(base_event_row, pending_modifications, cal, added_timezones):
    """
    Create a recurring event and handle its modifications/exceptions.

    Args:
        base_event_row (dict): The base event row from the CSV file.
        pending_modifications (list): A list of modification rows for the recurring event.
        cal (Calendar): The iCalendar object to which the events will be added.
        added_timezones (set): A set of already added timezones.
    """
    # Base recurring event
    base_event = create_event(base_event_row, cal, added_timezones)
    cal.add_component(base_event)

    # Apply modifications/exceptions
    for mod in pending_modifications:
        ts = int(mod["original_start_date"])
        recurrence_dt = datetime.fromtimestamp(ts / 1000, tz=pytz.timezone(DEFAULT_TZ))
        if not mod.get("title", "").strip():
            # Delete occurrence: add EXDATE to base event
            base_event.add("exdate", recurrence_dt)
        else:
            # Modify occurrence
            mod_event = create_event(
                mod,
                cal,
                added_timezones,
                base_uid=base_event["uid"],
                recurrence_id=recurrence_dt,
            )
            if mod_event:
                cal.add_component(mod_event)

    base_event_row = None
    pending_modifications = []


# --- CSV to ICS ---
def csv_to_ics(csv_file, ics_file):
    """
    Convert a CSV file to an iCalendar (ICS) file.

    Args:
        csv_file (str): The path to the input CSV file.
        ics_file (str): The path to the output ICS file.
    """
    cal = Calendar()
    cal.add("prodid", "-//CSV to ICS Converter//")
    cal.add("version", "2.0")

    cal.add_component(create_vtimezone(DEFAULT_TZ))

    added_timezones = set()
    added_timezones.add(DEFAULT_TZ)

    with open(csv_file, newline="", encoding="utf-8-sig") as f:
        first_line = f.readline()
        delimiter = "\t" if "\t" in first_line else ","
        f.seek(0)
        reader = csv.DictReader(f, delimiter=delimiter)

        base_event_row = None
        pending_modifications = []

        for row in reader:
            orig_start = row.get("original_start_date", "").strip()
            orig_tz = row.get("original_timezone", "").strip()
            subject = row.get("title", "").strip()
            rrule = row.get("rrule")
            if orig_start == "0":
                orig_start = ""

            flag_new_recurring_without_rule = False
            if orig_start != "" and subject != "":
                orig_dt = datetime.fromtimestamp(
                    int(float(orig_start)) // 1000, pytz.timezone(orig_tz or DEFAULT_TZ)
                )
                dtstart, _, _, _ = get_start_end_datetime(row)
                if orig_dt == dtstart:
                    flag_new_recurring_without_rule = True

            if (not orig_start or flag_new_recurring_without_rule) and base_event_row:
                create_recurring_event(
                    base_event_row, pending_modifications, cal, added_timezones
                )

            if rrule or flag_new_recurring_without_rule:
                # Base recurring event
                base_event_row = row
                pending_modifications = []
            elif orig_start:
                # Modification
                pending_modifications.append(row)
            else:
                # Single event
                ev = create_event(row, cal, added_timezones)
                if ev:
                    cal.add_component(ev)

        if base_event_row:
            create_recurring_event(
                base_event_row, pending_modifications, cal, added_timezones
            )

    with open(ics_file, "wb") as f:
        f.write(cal.to_ical())

    print(f"Converted {csv_file} → {ics_file}")


if __name__ == "__main__":
    csv_to_ics(CSV_FILE, ICS_FILE)
