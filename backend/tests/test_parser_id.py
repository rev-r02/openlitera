"""Test ID parsing from source_url fragments and various identifier patterns."""

from app.domain.models import Availability
from app.providers.ndl_search.parser import parse_sru_response

MINIMAL_PAYLOAD = """<?xml version="1.0" encoding="utf-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
  <numberOfRecords>1</numberOfRecords>
  <records>
    <record>
      <recordSchema>info:srw/schema/1/dc-v1.1</recordSchema>
      <recordPacking>xml</recordPacking>
      <recordData>
        <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                 xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
                 xmlns:dc="http://purl.org/dc/elements/1.1/"
                 xmlns:dcterms="http://purl.org/dc/terms/"
                 xmlns:dcndl="http://ndl.go.jp/dcndl/terms/"
                 xmlns:foaf="http://xmlns.com/foaf/0.1/">
          <dcndl:BibAdminResource rdf:about="https://ndlsearch.ndl.go.jp/books/R100000002-I000009999999#material">
            <dcterms:description>type : book</dcterms:description>
            <dcndl:bibRecordCategory>R100000002</dcndl:bibRecordCategory>
          </dcndl:BibAdminResource>
          <dcndl:BibResource rdf:about="https://ndlsearch.ndl.go.jp/books/R100000002-I000009999999#material">
            <dcterms:identifier rdf:datatype="http://ndl.go.jp/dcndl/terms/NDLBibID">999999999</dcterms:identifier>
            <dcterms:title>Test Book</dcterms:title>
            <dc:title>
              <rdf:Description>
                <rdf:value>Test Book</rdf:value>
                <dcndl:transcription>Test Transcription</dcndl:transcription>
              </rdf:Description>
            </dc:title>
            <dcterms:publisher>
              <foaf:Agent><foaf:name>Test Publisher</foaf:name></foaf:Agent>
            </dcterms:publisher>
            <dcterms:issued rdf:datatype="http://ndl.go.jp/dcndl/terms/issued">2025-01</dcterms:issued>
            <dcterms:language rdf:datatype="http://purl.org/dc/terms/ISO639-2">jpn</dcterms:language>
            <dcndl:materialType rdf:resource="http://ndl.go.jp/ndltype/Book" rdfs:label="Book"/>
          </dcndl:BibResource>
          <dcndl:Item rdf:about="https://ndlsearch.ndl.go.jp/books/R100000002-I000009999999#item">
            <dcndl:holdingAgent>
              <foaf:Agent>
                <foaf:name xml:lang="ja">国立国会図書館</foaf:name>
                <dcterms:identifier rdf:datatype="http://ndl.go.jp/dcndl/terms/NDLLibCode">0000</dcterms:identifier>
              </foaf:Agent>
            </dcndl:holdingAgent>
            <dcndl:callNumber>913.6/T-1</dcndl:callNumber>
          </dcndl:Item>
        </rdf:RDF>
      </recordData>
    </record>
  </records>
</searchRetrieveResponse>"""

MINIMAL_PAYLOAD_NO_ID = """<?xml version="1.0" encoding="utf-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
  <numberOfRecords>1</numberOfRecords>
  <records>
    <record>
      <recordSchema>info:srw/schema/1/dc-v1.1</recordSchema>
      <recordPacking>xml</recordPacking>
      <recordData>
        <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                 xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
                 xmlns:dc="http://purl.org/dc/elements/1.1/"
                 xmlns:dcterms="http://purl.org/dc/terms/"
                 xmlns:dcndl="http://ndl.go.jp/dcndl/terms/"
                 xmlns:foaf="http://xmlns.com/foaf/0.1/">
          <dcndl:BibAdminResource rdf:about="https://ndlsearch.ndl.go.jp/books/d2208644#material">
            <dcterms:description>type : article</dcterms:description>
            <dcndl:bibRecordCategory>R000000004</dcndl:bibRecordCategory>
          </dcndl:BibAdminResource>
          <dcndl:BibResource rdf:about="https://ndlsearch.ndl.go.jp/books/d2208644#material">
            <dcterms:title>Article Without NDLBibID</dcterms:title>
            <dc:creator>Test Author</dc:creator>
            <dcndl:materialType rdf:resource="http://ndl.go.jp/ndltype/Article" rdfs:label="Article"/>
          </dcndl:BibResource>
        </rdf:RDF>
      </recordData>
    </record>
  </records>
</searchRetrieveResponse>"""


def test_parses_minimal_record() -> None:
    page = parse_sru_response(MINIMAL_PAYLOAD.encode("utf-8"), "ndl_search")

    assert len(page.records) == 1
    record = page.records[0]
    assert record.id == "ndl_search:999999999"
    assert record.title == "Test Book"
    assert record.title_transcription == "Test Transcription"
    assert record.identifiers["NDLBibID"] == "999999999"
    assert record.source_url == "https://ndlsearch.ndl.go.jp/books/R100000002-I000009999999"
    assert record.holdings[0].library == "国立国会図書館"
    assert record.holdings[0].call_number == "913.6/T-1"


def test_parses_record_without_ndlbibid() -> None:
    page = parse_sru_response(MINIMAL_PAYLOAD_NO_ID.encode("utf-8"), "ndl_search")

    assert len(page.records) == 1
    record = page.records[0]
    assert record.id == "ndl_search:d2208644"
    assert record.title == "Article Without NDLBibID"
    assert record.source_url == "https://ndlsearch.ndl.go.jp/books/d2208644"
    assert record.availability == Availability.UNKNOWN
