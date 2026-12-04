"""Auto welcome in the Main & Support group (owner order 1 Dec 2026).

Since 1 Dec 20:28 the welcome goes ONLY to the joiner as a private DM —
nobody else in the group sees it. The 100-member celebration still posts
in the group.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.bot.handlers import welcome as welcome_h


class FakeBot:
    def __init__(self, count=50):
        self.count = count
        self.dms: list = []

    async def send_message(self, chat_id, text, parse_mode=None, **kwargs):
        self.dms.append((chat_id, text, parse_mode))
        return None

    async def get_chat_member_count(self, chat_id):
        return self.count


class FakeWelcomeMessage:
    def __init__(self, chat_id, members, count=50):
        self.chat = SimpleNamespace(id=chat_id)
        self.new_chat_members = members
        self.sent: list = []
        self.bot = FakeBot(count)

    async def answer(self, text, parse_mode=None, **kwargs):
        self.sent.append((text, parse_mode))
        return None


def _member(user_id, first_name="Rahim", is_bot=False):
    return SimpleNamespace(id=user_id, first_name=first_name, is_bot=is_bot)


async def test_welcome_dm_only_to_joiner():
    """The welcome is a private DM to the joiner — nothing is posted
    in the group for anyone else to see."""
    msg = FakeWelcomeMessage(welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")])
    await welcome_h.welcome_new_members(msg)
    assert msg.sent == []
    assert len(msg.bot.dms) == 1
    chat_id, text, parse_mode = msg.bot.dms[0]
    assert chat_id == 771
    assert parse_mode == "HTML"
    assert "Welcome to PLAY POINT" in text
    assert "Rahim" in text
    assert "tg://user?id=771" in text
    assert "playpointbd_official_bot" in text
    assert "bKash" in text


async def test_welcome_ignores_other_groups():
    msg = FakeWelcomeMessage(-1006095775950, [_member(771, "Rahim")])  # Payment Proof
    await welcome_h.welcome_new_members(msg)
    assert msg.bot.dms == []
    assert msg.sent == []


async def test_welcome_skips_bots():
    msg = FakeWelcomeMessage(
        welcome_h.MAIN_GROUP_CHAT_ID,
        [_member(1, "SomeBot", is_bot=True), _member(772, "Karim")],
    )
    await welcome_h.welcome_new_members(msg)
    assert len(msg.bot.dms) == 1
    assert msg.bot.dms[0][0] == 772
    assert "Karim" in msg.bot.dms[0][1]
    assert "SomeBot" not in msg.bot.dms[0][1]
    assert msg.sent == []


def test_welcome_text_escapes_name():
    text = welcome_h.build_welcome_text("<b>NotBold</b>", 771)
    assert "<b>NotBold</b>" not in text
    assert "&lt;b&gt;NotBold&lt;/b&gt;" in text


async def test_milestone_post_at_100_members():
    """Smart batch 3 #35: the 100th member gets a celebration post
    in the group right after their private welcome DM."""
    msg = FakeWelcomeMessage(
        welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")], count=100
    )
    await welcome_h.welcome_new_members(msg)
    assert len(msg.bot.dms) == 1
    assert len(msg.sent) == 1
    assert "100 members" in msg.sent[0][0]


async def test_no_milestone_below_100():
    msg = FakeWelcomeMessage(
        welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")], count=99
    )
    await welcome_h.welcome_new_members(msg)
    assert len(msg.bot.dms) == 1
    assert msg.sent == []


class FakeFailingBot(FakeBot):
    async def send_message(self, chat_id, text, parse_mode=None, **kwargs):
        raise RuntimeError("bot was blocked by the user")


async def test_welcome_dm_failure_is_silent():
    """A joiner who never pressed /start cannot be DM-ed — the handler
    must not crash and must not fall back to a group post."""
    msg = FakeWelcomeMessage(welcome_h.MAIN_GROUP_CHAT_ID, [_member(771, "Rahim")])
    msg.bot = FakeFailingBot(50)
    await welcome_h.welcome_new_members(msg)
    assert msg.sent == []
