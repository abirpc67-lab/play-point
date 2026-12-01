"""PLAY POINT — register all bot routers (order matters: misc last)."""
from __future__ import annotations

from aiogram import Dispatcher

from app.bot.handlers import admin, buy, dashboard, free_items, join, misc, orders, payments, sell, start, wallet, welcome


def register_all(dp: Dispatcher) -> None:
    for router in (
        start.router,
        join.router,
        welcome.router,
        dashboard.router,
        buy.router,
        sell.router,
        free_items.router,
        wallet.router,
        orders.router,
        payments.router,
        admin.router,
        misc.router,
    ):
        dp.include_router(router)
