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
    """The time on a 12-hour clock: "six thirty in the evening"."""
    if when.minute == 0 and when.hour in (0, 12):
        return "noon" if when.hour else "midnight"
    if when.minute == 0:
        minute = "o'clock"
    elif when.minute < 10:
        minute = f"oh {ONES[when.minute]}"
    else:
        minute = number(when.minute)
    period = "in the morning" if when.hour < 12 else "in the afternoon" if when.hour < 18 \
        else "in the evening" if when.hour < 21 else "at night"
    return f"{number(when.hour % 12 or 12)} {minute} {period}"


def day_and_clock(when: dt.datetime) -> str:
    """"Wednesday, March fourth twenty twenty-six, at nine o'clock in the morning"."""
    return (f"{when:%A}, {when:%B} {DAYS[when.day - 1]} twenty {number(when.year - 2000)}, "
            f"at {clock(when)}")
