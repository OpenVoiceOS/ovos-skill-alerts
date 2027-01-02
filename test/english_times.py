"""English times and dates in words for the tests, written without chronologia."""
import datetime as dt

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen").split()
TENS = "zero ten twenty thirty forty fifty".split()
DAYS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
        "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth "
        "twenty-first twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth "
        "twenty-seventh twenty-eighth twenty-ninth thirtieth thirty-first").split()


def number(n: int) -> str:
    if n < 20:
        return ONES[n]
    return TENS[n // 10] + (f"-{ONES[n % 10]}" if n % 10 else "")


def clock(when: dt.datetime) -> str:
    """The time on a 12-hour clock: "half past six in the evening"."""
    if when.minute == 0 and when.hour in (0, 12):
        return "noon" if when.hour else "midnight"
    hour, minute = when.hour, when.minute
    period = "in the morning" if hour < 12 else "in the afternoon" if hour < 18 \
        else "in the evening" if hour < 21 else "at night"
    if minute == 0:
        return f"{number(hour % 12 or 12)} o'clock {period}"
    if minute > 30:
        hour, minute, side = hour + 1, 60 - minute, "to"
    else:
        side = "past"
    if minute in (15, 30):
        count = "quarter" if minute == 15 else "half"
    else:
        count = number(minute)
        if minute % 5:
            count += " minute" if minute == 1 else " minutes"
    return f"{count} {side} {number(hour % 12 or 12)} {period}"


def day_and_clock(when: dt.datetime) -> str:
    """"Wednesday, March fourth twenty twenty-six, at nine o'clock in the morning"."""
    return (f"{when:%A}, {when:%B} {DAYS[when.day - 1]} twenty {number(when.year - 2000)}, "
            f"at {clock(when)}")
