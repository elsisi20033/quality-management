"""Shared by the parts of «أوردرات العيش»: the settings, and the branches a person orders for or sees."""
from ..models import BakerySettings, Branch
from ..page_memo import once
from ..permissions import allowed_branches, can


def settings():
    return once("bakery settings", BakerySettings.get)


def bread_branches():
    """The branches that get bread: the working sales branches."""
    return Branch.objects.filter(active=True, type="sales")


def order_branches(user):
    """The ones this person sees the orders of."""
    return allowed_branches(user, bread_branches())


def seen_branches(user):
    """The branches on the bakery's page: all of them for the bakery, a person's own for the others. Stopped ones too:
    they are in the earlier days."""
    return Branch.objects.all() if can(user, "bread_make.view") else allowed_branches(user)
