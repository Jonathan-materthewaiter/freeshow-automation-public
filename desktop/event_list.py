"""Presentation filtering for the mobile event list; the cache stays untouched."""
from datetime import date


def visible_events(events, locations, archive=False, today=None):
    day = (today or date.today()).isoformat()
    selected = set(locations)
    matching = (event for event in events if event['location'] in selected
                and (event['date'] < day) == archive)
    return sorted(matching, key=lambda event: (event['date'], event['time'], event['location'], event['id']),
                  reverse=archive)
