"""Teikoku (Imperial Diet) meeting-record provider."""

from app.domain.models import ProviderCapabilities
from app.providers.parliament.base import ParliamentProvider


class TeikokuProvider(ParliamentProvider):
    capabilities = ProviderCapabilities(
        id="teikoku",
        title="帝国議会会議録",
        description=(
            "Стенограммы Имперского парламента Японии (1890–1947): "
            "заседания, выступления и полные тексты"
        ),
        domains=["parliament", "speeches", "history"],
        record_schemas=["teikoku"],
        max_page_size=100,
        default_page_size=20,
        supports_facets=False,
        supports_sort=False,
        supports_fulltext=True,
        supports_holdings=False,
        requires_auth=False,
        license_note=(
            "Авторские права на выступления принадлежат выступавшим; "
            "массовая выгрузка не рекомендуется."
        ),
    )

    speech_record_type = "imperial_speech"
    meeting_record_type = "imperial_meeting"
    supports_speaker_role = False
    supports_speaker_election = True


__all__ = ["TeikokuProvider"]
