"""The public scan (tools/public_scan.py): the people check on data tables, and the archive paths it reads.

The buyer prospector's bundled buyers file named private buyers with their mailing addresses in public from
the first release, and the scan never looked: its folder is skipped for the line checks, and inside the
skill archive its path (data/...) matched the top-level data/ skip. These pin the rule that would have
caught it. Every name and address here is invented. Zero network, no private map needed.

Run: python -m pytest tests/test_public_scan.py
"""
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import public_scan as S  # noqa: E402

HEADER = "FIPS,County Name,County State,BuyerFullName,BuyerCity,BuyerState,BuyerAddress,BuyerZIP,BuyerPurchases6MSum\n"


def kind(name):
    return S.name_kind(name)[0]


def scanner(**rules):
    base = {"skip": ["skills/*/data/**", "data/**"], "street_ok_words": ["example", "sample"]}
    base.update(rules)
    return S.Scanner(base)


def test_company_forms_and_business_words_are_companies():
    for name in ("DEMO HOLDINGS LLC", "Demo Homes, L.L.C.", "SAMPLE PROPERTY GROUP", "DEMO RENTALS INC",
                 "SAMPLE CAPITAL LP", "DEMO BANK NA", "KEYDEMOBANK NA", "CITY OF SAMPLETOWN", "SAMPLE COUNTY",
                 "DEMO HOUSING AUTHORITY", "SAMPLE REAL ESTATE", "DEMO BUILDERS CO", "SAMPLE FAMILY LLC",
                 "SAMPLE BANK NA TRUSTEE", "DEMO TRUST COMPANY CUSTODIAN"):
        assert kind(name) == "company", name


def test_people_trusts_estates_and_names_inside_are_people():
    for name in ("SAMPLE JORDAN", "Demo Pat Q", "SAMPLE JORDAN & DEMO PAT", "SAMPLE FAMILY TRUST",
                 "DEMO PAT REVOCABLE LIVING TRUST", "ESTATE OF SAMPLE JORDAN", "SAMPLE JORDAN HEIRS",
                 "DEMO PAT TR", "SAMPLE JORDAN CO-TRUSTEE", "DEMO HOLDINGS LLC C/O SAMPLE JORDAN",
                 "DEMO TRUST CO CUSTODIAN FBO SAMPLE JORDAN IRA", "SAMPLE JORDAN DBA DEMO HOMES",
                 "DEMO HOMES LLC & SAMPLE JORDAN", "SAMPLE NA", "SAMPLE JORDAN ETUX"):
        assert kind(name) == "person", name


def test_blank_names_are_neither():
    for name in ("", "   ", None, "nan"):
        assert kind(name) == "blank"
    assert not S.is_company_name("") and S.is_company_name("DEMO LLC")


def test_name_and_contact_columns():
    head = ["FIPS", "County Name", "County State", "BuyerFullName", "BuyerCity", "BuyerAddress", "BuyerZIP"]
    assert S.name_columns(head) == [3]
    assert S.contact_columns(head) == [5, 6]
    assert S.name_columns(["fips", "state", "county", "name"]) == [3]
    assert S.contact_columns(["fips", "state", "county", "name"]) == [], "a county list reaches nobody"


# A ZIP is enough to reach a person, and a street spelled out here would trip this file's own line scan.
def test_a_table_naming_people_is_one_finding_without_the_name():
    text = (HEADER + "00001,Sample,TS,DEMO HOLDINGS LLC,Demo City,TS,,00001,4\n"
            "00001,Sample,TS,SAMPLE JORDAN,Demo City,TS,,00002,3\n"
            "00001,Sample,TS,DEMO PAT LIVING TRUST,Demo City,TS,,00003,2\n")
    found = scanner().scan_table("buyers.csv", text)
    assert len(found) == 1
    rel, line, what, msg = found[0]
    assert (rel, line, what) == ("buyers.csv", 3, "people") and msg.startswith("2 row(s)")
    assert "SAMPLE" not in msg and "00002" not in msg, "a finding never prints a name or an address"


def test_company_rows_invented_addresses_and_tables_without_contacts_pass():
    companies = HEADER + "00001,Sample,TS,DEMO HOLDINGS LLC,Demo City,TS,,00001,4\n"
    invented = HEADER + "00001,Sample,TS,SAMPLE JORDAN,Demo City,TS,123 Example St,00001,3\n"
    no_contact = HEADER + "00001,Sample,TS,SAMPLE JORDAN,Demo City,TS,,,3\n"
    counties = "fips,state,county,name\n00001,TS,Sample,Sample Jordan\n"
    sc = scanner()
    assert sc.scan_table("a.csv", companies) == []
    assert sc.scan_table("b.csv", invented) == []
    assert sc.scan_table("c.csv", no_contact) == []
    assert sc.scan_table("d.csv", counties) == []


def test_tables_are_read_in_skipped_folders_and_inside_skill_archives(tmp_path):
    people = HEADER + "00001,Sample,TS,SAMPLE JORDAN,Demo City,TS,,00002,3\n"
    data = tmp_path / "skills" / "demo-skill" / "data"
    data.mkdir(parents=True)
    (data / "buyers.csv").write_text(people, encoding="utf-8")
    dist = tmp_path / "dist"
    dist.mkdir()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("data/buyers.csv", people)
        z.writestr("SKILL.md", "# Demo\n")
    (dist / "demo-skill.skill").write_bytes(buf.getvalue())
    found = scanner().scan_tree(tmp_path)
    where = sorted((f[0], f[2]) for f in found)
    assert where == [("dist/demo-skill.skill!data/buyers.csv", "people"),
                     ("skills/demo-skill/data/buyers.csv", "people")], where
    ok = scanner(people_tables_ok=["skills/demo-skill/data/buyers.csv"]).scan_tree(tmp_path)
    assert ok == [], "a reviewed table is allowed, in the tree and in the archive built from it"


def test_archive_members_are_skipped_by_the_path_they_were_built_from():
    assert S.member_path("dist/demo.skill", "data/x.csv") == "skills/demo/data/x.csv"
    assert S.member_path("dist/demo.plugin", "data/x.json") == "plugins/demo/data/x.json"
    assert S.member_path("docs/demo.zip", "data/x.csv") == "data/x.csv"
    sc = S.Scanner({"skip": ["data/**", "skills/kept/data/**"]})
    assert not sc.skip(S.member_path("dist/demo.skill", "data/notes.md")), \
        "the top-level data/ rule no longer hides a skill's data folder inside its archive"
    assert sc.skip(S.member_path("dist/kept.skill", "data/notes.md"))
