"""Door knocking in Slack, saved on the DataSift record (the owner's ask, 2026-12-03).

One private Slack channel works like an app for knocking foreclosure doors. It shows one list of houses
in driving order, each with buttons for directions, the DataSift record and the result. A result is tapped
or typed, and it lands on that house's record: the attempt number, the status, the date, when to go back,
and a note on the message board in the person's own words.

    settings.py   the results a knock can have, and the stage's settings
    words.py      what a typed message means, by rule (no network, no model)
    doors.py      which houses, what the record says about each, the driving order, the links
    logbook.py    the one place a knock is saved, retried and undone
    screen.py     the list as Slack shows it, and the forms
    chat.py       what a message, a tap or a form means, and what is said back
    worker.py     the door thread: it works through what was written down, one thing at a time
    setup.py      the fields in DataSift, the channel, the proof on a test record

Three rules hold everywhere here:
  * Written down first. A tap, a form or a message is in the database before Slack is told it arrived, so
    a restart never loses a knock and never counts one twice.
  * A house is never guessed. Two that could match is a question, and every answer names the street.
  * Practice until the playbook says live. The stage door_knocks in `mode: plan` runs the whole thing in
    Slack and writes nothing to DataSift.
"""
