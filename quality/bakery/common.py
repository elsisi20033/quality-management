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


def schedule_branches(user):
    """The ones whose fixed schedule this person writes: all of them for the production, their own for the operations."""
    everyone = can(user, "bread_make.view") or can(user, "bakery_settings.edit")
    return bread_branches() if everyone else order_branches(user)


def fills(user, to_store):
    """Does this person make this order ready: the store's people for the store's orders, the bakery's for the others?"""
    return can(user, "bread_store.view" if to_store else "bread_make.view")


def may_see(user, slot):
    return can(user, "bread_order.view") or fills(user, slot.to_store)


def fills_any(user):
    return fills(user, False) or fills(user, True)


def seen_branches(user):
    """The branches on the bakery's page: all of them for the bakery and the store, a person's own for the others.
    Stopped ones too: they are in the earlier days."""
    return Branch.objects.all() if fills_any(user) else allowed_branches(user)
