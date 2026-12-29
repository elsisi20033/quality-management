"""For the templates of «أوردرات العيش» (quality/bakery/)."""
from django import template

from ..bakery.times import day_words, deadline_words, left_words, time_words

register = template.Library()
register.filter("time_words", time_words)
register.filter("day_words", day_words)
register.filter("left_words", left_words)
register.filter("deadline_words", deadline_words)
