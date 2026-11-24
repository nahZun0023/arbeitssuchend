"""Structured JSON -> professional LaTeX-style PDFs (weasyprint)."""
import html, weasyprint
e = lambda s: html.escape(str(s or ""))
CSS = """@page{size:A4;margin:12mm 16mm}
body{font:9.6pt/1.3 'Latin Modern Roman','CMU Serif','Times New Roman',serif;color:#1a1a1a}
h1{text-align:center;font-size:25pt;font-weight:normal;font-variant:small-caps;letter-spacing:1.5pt;margin:0}
.ct{text-align:center;font-size:9pt;margin:3pt 0 6pt;color:#333}.ct span+span:before{content:'  ·  '}
h2{font-size:11pt;font-weight:bold;font-variant:small-caps;letter-spacing:1pt;border-bottom:.7pt solid #1a1a1a;margin:7pt 0 3pt;padding-bottom:1pt}
.r{display:flex;justify-content:space-between;margin-top:3.5pt}.r b{font-size:10.5pt}.r i,.r em{font-size:9.5pt}
.o{font-style:italic;margin:0}ul{margin:2pt 0 2pt;padding-left:13pt}li{margin:1pt 0}p{margin:2pt 0}
.sk{margin:1.5pt 0}.sk b{display:inline-block;min-width:92pt}
.L{font-size:10.5pt;line-height:1.5}.L .from{text-align:right;font-size:9.5pt;margin-bottom:22pt}.L .to{margin-bottom:14pt}
.L .sub{font-weight:bold;margin:12pt 0 12pt}.L p{margin:0 0 9pt;text-align:justify}"""

def pdf(body, path):
    weasyprint.HTML(string=f"<meta charset=utf-8><style>{CSS}</style><body>{body}").write_pdf(path)

def row(a, b, c=""): return f"<div class=r><span><b>{e(a)}</b></span><span><i>{e(c)}</i></span></div><p class=o>{e(b)}</p>"

def cv(c):
    h = f"<h1>{e(c['name'])}</h1><div class=ct>" + "".join(f"<span>{e(x)}</span>" for x in c["contact"]) + "</div>"
    h += f"<h2>Profile</h2><p>{e(c['summary'])}</p><h2>Experience</h2>"
    for x in c["experience"]:
        h += row(x["title"], f"{x['org']}, {x['place']}", x["dates"]) + "<ul>" + "".join(f"<li>{e(b)}</li>" for b in x["bullets"]) + "</ul>"
    h += "<h2>Education</h2>"
    for x in c["education"]:
        h += row(x["title"], f"{x['org']}, {x['place']}", x["dates"]) + (f"<p>{e(x.get('detail'))}</p>" if x.get("detail") else "")
    h += "<h2>Skills</h2>" + "".join(f"<p class=sk><b>{e(s['label'])}</b> {e(s['items'])}</p>" for s in c["skills"])
    h += f"<h2>Languages</h2><p>{e(' · '.join(c['languages']))}</p>"
    return h

def letter(c, l):
    me = "<br>".join(e(x) for x in [c["name"], *c["contact"]])
    return (f"<div class=L><div class=from>{me}</div><div class=to>{e(l['recipient'])}<br>Berlin</div>"
            f"<div class=sub>{e(l['subject'])}</div><p>{e(l['salutation'])}</p>"
            + "".join(f"<p>{e(p)}</p>" for p in l["paragraphs"]) + f"<p>{e(l['closing'])}<br><br>{e(c['name'])}</p></div>")

def email(to, subj, body):
    return f"<div class=L><p><b>To:</b> {e(to)}<br><b>Subject:</b> {e(subj)}</p><hr>" + "".join(f"<p>{e(p)}</p>" for p in body.split("\n\n")) + "</div>"
