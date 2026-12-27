"""Kokkai (National Diet) meeting-record provider."""

from app.domain.models import ProviderCapabilities
from app.providers.parliament.base import ParliamentProvider


class KokkaiProvider(ParliamentProvider):
    capabilities = ProviderCapabilities(
        id="kokkai",
        title="国会会議録",
        description=(
            "Стенограммы Национального парламента Японии с 1947 года: "
            "заседания, выступления и полные тексты"
        ),
        domains=["parliament", "speeches"],
        record_schemas=["kokkai"],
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

    speech_record_type = "parliament_speech"
    meeting_record_type = "parliament_meeting"
    supports_speaker_role = True
    supports_speaker_election = False


__all__ = ["KokkaiProvider"]
