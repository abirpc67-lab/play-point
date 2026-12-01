"""Auto welcome in the Main & Support group (owner order 1 Dec 2026)."""
from __future__ import annotations

from types import SimpleNamespace

from app.bot.handlers import welcome as welcome_h


class FakeWelcomeMessage:
    def __init__(self, chat_id, members):
        self.chat = SimpleNamespace(id=chat_id)
        self.new_chat_members = members
        self.sent: list = []

    async def answer(self, text, parse_mode=None, **kwargs):
        self.sent.append((text, parse_mode))
        return None


def _member(user_id, first_name="Rahim", is_bot=False):
    return SimpleNamespace(id=user_id, first_name=first_name, is_bot=is_bot)


async def test_welcome_sent_in_main_group():
    msg = FakeWelcomeMessage(welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")])
    await welcome_h.welcome_new_members(msg)
    assert len(msg.sent) == 1
    text, parse_mode = msg.sent[0]
    assert parse_mode == "HTML"
    assert "Welcome to PLAY POINT" in text
    assert "Rahim" in text
    assert "tg://user?id=771" in text
    assert "playpointbd_official_bot" in text
    assert "bKash" in text


async def test_welcome_ignores_other_groups():
    msg = FakeWelcomeMessage(-5167898134, [_member(771, "Rahim")])  # Payment Proof
    await welcome_h.welcome_new_members(msg)
    assert msg.sent == []


async def test_welcome_skips_bots():
    msg = FakeWelcomeMessage(
        welcome_h.MAIN_GROUP_CHAT_ID,
        [_member(1, "SomeBot", is_bot=True), _member(772, "Karim")],
    )
    await welcome_h.welcome_new_members(msg)
    assert len(msg.sent) == 1
    assert "Karim" in msg.sent[0][0]
    assert "SomeBot" not in msg.sent[0][0]


def test_welcome_text_escapes_name():
    text = welcome_h.build_welcome_text("<b>NotBold</b>", 771)
    assert "<b>NotBold</b>" not in text
    assert "&lt;b&gt;NotBold&lt;/b&gt;" in text


class FakeBotCounter:
    def __init__(self, count):
        self.count = count

    async def get_chat_member_count(self, chat_id):
        return self.count


async def test_milestone_post_at_100_members():
    """Smart batch 3 #35: the 100th member gets a celebration post
    right after their welcome."""
    msg = FakeWelcomeMessage(welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")])
    msg.bot = FakeBotCounter(100)
    await welcome_h.welcome_new_members(msg)
    assert len(msg.sent) == 2
    assert "100 members" in msg.sent[1][0]


async def test_no_milestone_below_100():
    msg = FakeWelcomeMessage(welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")])
    msg.bot = FakeBotCounter(99)
    await welcome_h.welcome_new_members(msg)
    assert len(msg.sent) == 1
