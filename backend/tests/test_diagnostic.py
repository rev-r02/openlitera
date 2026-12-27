import pytest

from app.core.errors import ParseError
from app.providers.ndl_search.parser import parse_sru_response


def test_parse_error_on_record_not_found() -> None:
    payload = b"""<?xml version="1.0" encoding="utf-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
  <diagnostics>
    <diagnostic xmlns="http://www.loc.gov/zing/srw/diagnostic/">
      <uri>info:srw/diagnostic/1/1</uri>
      <message>Record does not exist</message>
    </diagnostic>
  </diagnostics>
</searchRetrieveResponse>"""
    with pytest.raises(ParseError) as info:
        parse_sru_response(payload, "ndl_search")
    assert "Record does not exist" in str(info.value)
