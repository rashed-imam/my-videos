"""Tasks that help children grow: the skills, ready-made ideas, and when a task counts again."""
from datetime import date

# {skill: (picture, name, a short saying in simple words, its source)}
SKILLS = {
    "faith": ("\U0001f54c", "Faith", "Allah loves the good deeds you keep doing, even small ones.", "Sahih al-Bukhari 6464"),
    "kindness": ("\U0001f49b", "Kindness", "Wish for others the good that you wish for yourself.", "Sahih al-Bukhari 13"),
    "patience": ("\U0001f319", "Patience", "The strong one is the one who stays in control when angry.", "Sahih al-Bukhari 6114"),
    "talking": ("\U0001f4ac", "Talking and listening", "Say something good, or stay quiet.", "Sahih al-Bukhari 6018"),
    "helping": ("\U0001f91d", "Helping", "The Prophet \ufdfa helped with the work at home.", "Sahih al-Bukhari 676"),
    "learning": ("\U0001f4d6", "Learning", "The best of you learn the Quran and teach it.", "Sahih al-Bukhari 5027"),
}
HOW = {"tick": "Tap when it is done", "tell": "Tell in a few words how it went", "timer": "A timer runs for some minutes"}
REPEAT = {"daily": "Every day", "weekly": "Every week", "once": "Once"}
PLANTS = ((15, "\U0001f333"), (7, "\U0001f337"), (3, "\U0001f33f"), (1, "\U0001f331"), (0, "\U0001f330"))  # stars needed for each

# (title, skill, how, minutes of the timer, extra video minutes, repeat). Kindness and worship start without minutes:
# children go on being kind for its own sake when they are thanked, less so when they are paid (Ulber et al., 2016)
IDEAS = (
    ("Pray on time today", "faith", "tick", 0, 0, "daily"),
    ("Read or listen to the Quran", "faith", "timer", 10, 0, "daily"),
    ("Say three things you thank Allah for", "faith", "tell", 0, 0, "daily"),
    ("Make dua for someone who needs it", "faith", "tick", 0, 0, "daily"),
    ("Do one secret good deed", "kindness", "tick", 0, 0, "weekly"),
    ("Share something you like. How did they feel?", "kindness", "tell", 0, 0, "weekly"),
    ("Make someone at home smile. What did you do?", "kindness", "tell", 0, 0, "daily"),
    ("Do something kind for a neighbour", "kindness", "tell", 0, 0, "weekly"),
    ("When you felt angry, what did you do to calm down?", "patience", "tell", 0, 0, "weekly"),
    ("Sit quietly and breathe slowly", "patience", "timer", 3, 0, "daily"),
    ("Let someone else go first", "patience", "tick", 0, 0, "daily"),
    ("Finish something hard without giving up. What was it?", "patience", "tell", 0, 10, "weekly"),
    ("Say salam first to everyone at home", "talking", "tick", 0, 0, "daily"),
    ("Ask someone about their day and listen. What did they say?", "talking", "tell", 0, 0, "daily"),
    ("Call a grandparent or relative", "talking", "tell", 0, 10, "weekly"),
    ("Say sorry, or forgive someone", "talking", "tick", 0, 0, "weekly"),
    ("Tidy your room", "helping", "tick", 0, 15, "daily"),
    ("Help in the kitchen", "helping", "tick", 0, 15, "daily"),
    ("Help a brother or sister with something", "helping", "tell", 0, 10, "weekly"),
    ("Water the plants or feed an animal", "helping", "tick", 0, 10, "daily"),
    ("Read a book", "learning", "timer", 20, 15, "daily"),
    ("Finish your homework", "learning", "tick", 0, 30, "daily"),
    ("Learn a short surah or dua. Which one?", "learning", "tell", 0, 10, "weekly"),
    ("Teach someone what you learned today. What was it?", "learning", "tell", 0, 10, "weekly"),
)
# What a parent can say. It names what the child did, which helps more than "good boy"
PRAISE = {
    "faith": "MashaAllah! You remembered it by yourself.", "kindness": "MashaAllah, that was kind. You thought of someone else.",
    "patience": "MashaAllah! That was hard, and you stayed calm.", "talking": "I like how you listened and talked.",
    "helping": "JazakAllahu khairan, that really helped us.", "learning": "MashaAllah! You kept going until it was done.",
}
AGAIN = "Almost! Try once more, and ask me if you need help."


def period(repeat, today=None):
    """A task can be done once in each of these."""
    today = today or date.today()
    if repeat == "daily":
        return today.isoformat()
    return "{}-W{:02}".format(*today.isocalendar()) if repeat == "weekly" else ""


def plant(stars):
    return next(picture for needed, picture in PLANTS if stars >= needed)
