import asyncio

import pytest

from deck.actions import ActionError
from deck.audio.fake import FakeAudio


def test_fake_audio_keeps_changes_and_reports_closed_apps():
    async def scenario():
        audio = FakeAudio()
        await audio.set_volume("Discord.exe", 0.4)
        await audio.set_muted("Discord.exe", True)
        discord = next(a for a in await audio.list_apps() if a.process == "Discord.exe")
        assert (discord.volume, discord.muted) == (0.4, True)
        with pytest.raises(ActionError, match="app_not_running"):
            await audio.set_volume("Closed.exe", 1.0)

    asyncio.run(scenario())
