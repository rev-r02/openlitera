import pathlib

text = pathlib.Path("/tmp/koda-desktop-acXXuJ/sru_xml.xml").read_text(encoding="utf-8")
idx = text.find("<record>")
print(text[idx + 3000 : idx + 7600])
