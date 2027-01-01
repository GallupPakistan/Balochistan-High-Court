"""
Balochistan High Court cause list PDF parser.

Left column (x < 200): serial, case number, qisam, 12-hindson ka Case ID
Right column:          petitioner vs respondent, phir neeche dono taraf ke wakeel
Jo PDF jaanch mein fail ho (har Case ID ka apna case na ho, naam khali hon waghera) us par ParseError
aata hai, aur us ka data save nahi hota.
"""
import re
from datetime import datetime
from pathlib import Path

import pdfplumber

BENCHES = {"principal_seat_quetta": "Principal Seat Quetta", "sibi_bench": "Sibi Bench",
           "turbat_bench": "Turbat Bench", "loralai_bench": "Loralai Bench", "khuzdar_bench": "Khuzdar Bench",
           "services_tribunal": "Services Tribunal", "customs_tribunal": "Customs Tribunal",
           "election_tribunal": "Election Tribunal"}
LEFT_X, ROOM_X = 200, 480

HEADING = re.compile(r"^(?:FOR|UNDER) [A-Z][A-Z ./&-]{4,}$")        # FOR NON-PROSECUTION, UNDER OFFICE OBJECTION bhi
ID = re.compile(r"(?<!\d)1[08]0[1-8]0\d{7}(?!\d)")
CASE = re.compile(r"^(?:(\d{1,3})\s+)?([A-Z][A-Za-z .()&]*?-\s?\d+/\d{4})\s*(.*)$")
CMA = re.compile(r"^(?:(\d{1,3})\s+)?CMA\b\s*(.*)$")
SERIAL_ONLY = re.compile(r"^(\d{1,3})\s+([A-Z][A-Za-z .()&]*-?)$")
NOISE = re.compile(r"^(?:\d+\s+)?(?:O/R|PB)?\s*Att:|^O/R\b|^\d+ PB\b|^\d+ case objections?", re.I)
LAWYER = re.compile(r"^(?:(?:Mr|Ms|Mrs|Miss)\b\.?|In Person|(?:Additional|Assistant|Deputy)\b|"
                    r"(?:Advocate|Attorney|Prosecutor) General)")
TITLE = re.compile(r"\b(?:Mr|Ms|Mrs)\.\s?[A-Z]|In Person|(?<!Through )(?:Advocate|Attorney|Prosecutor) General$")
FOOTER = re.compile(r"^(?:Page\b|Printed\b|Print Date|\d+\s*(?:of|/)\s*\d+$)", re.I)

COURT_HEADER = re.compile(r"^(?:IN THE )?HIGH COURT\b")


class ParseError(Exception):
    pass


def ws(t):
    return re.sub(r"\s+", " ", t).strip()


def lines_of(words, tol=4):
    """words -> [(y, [(x0, x1, text), ...])], upar se neeche"""
    rows = []
    for w in sorted(words, key=lambda w: (w[1], w[0])):
        y = w[1]
        if rows and abs(rows[-1][0] - y) <= tol:
            rows[-1][1].append((w[0], w[2], w[4]))
        else:
            rows.append([y, [(w[0], w[2], w[4])]])
    return [(y, sorted(ws_)) for y, ws_ in rows]


def text_of(ws_):
    return ws(" ".join(t for _, _, t in ws_))


def split_gap(ws_, gap=14):
    """Wakeelon ki line ke do hisse: petitioner ke (left) aur respondent ke (right)."""
    parts = [[ws_[0]]]
    for w in ws_[1:]:
        (parts.append([w]) if w[0] - parts[-1][-1][1] > gap else parts[-1].append(w))
    return [(p[0][0], text_of(p)) for p in parts]


def names(text):
    text = re.sub(r"(Additional|Assistant|Deputy)[,;]?\s+(?=Advocate|Attorney|Prosecutor)", r"\1 ", text)
    parts = re.split(r"[,;]\s*|\s+(?=(?:Mr|Ms|Mrs|Miss)\.|In Person|"
                     r"(?:(?:Additional|Assistant|Deputy) )?(?:Advocate|Attorney|Prosecutor) General)", text)
    parts = [re.sub(r"^(Advocate|Attorney|Prosecutor) General$", r"\1 General", p.strip(" .,")) for p in parts]
    return [p for p in dict.fromkeys(parts) if len(p) > 2]


def finish_case(c):
    left = ws(" ".join(c.pop("_left")))
    ids = ID.findall(left)
    c["Case_ID"] = ids[0] if ids else ""
    left = ws(ID.sub(" ", left))
    if c["_cma"] is not None:
        m = re.search(r"([A-Z][A-Za-z .()&]*-\s?\d+/\d{4})\s*$", ws(re.sub(r"In\s*:", "", left)))
        c["Case_No"] = ws(m.group(1)) if m else ""
        c["Case_Type"] = "CMA - " + re.split(r":\s*\d+/\d{4}|In\s*:", left)[0].strip(" :")
    else:
        c["Case_Type"] = left
    parties, pet_adv, resp_adv, in_law, resp_x = [], [], [], False, None
    for _, words in c.pop("_right"):
        t = text_of(words)
        if not in_law and LAWYER.match(t) and parties:
            in_law = True
        if not in_law:
            parties.append(t)
            continue
        cells = split_gap(words)
        if len(cells) > 1:
            resp_x = min(resp_x or 9999, cells[-1][0])
        for x, cell in cells:
            (resp_adv if resp_x and x >= resp_x - 6 else pet_adv).append(cell)
    sides = re.split(r"\s(?:vs|v/s)\.?(?:\s|$)", " " + ws(" ".join(parties)) + " ", maxsplit=1, flags=re.I)
    c["Petitioner"] = ws(sides[0])
    c["Respondent"] = ws(sides[1]) if len(sides) == 2 else ""
    c["Advocates"] = "; ".join(dict.fromkeys(names(" ".join(pet_adv)) + names(" ".join(resp_adv))))
    c["CMAs"] = ws(" | ".join(c.pop("_cmas")))
    del c["_cma"], c["_y"]
    return c


def parse_pdf(path, bench_folder):
    path = Path(path)
    m = re.search(r"(\d{4}-\d\d-\d\d)", path.name)
    day = datetime.strptime(m.group(1), "%Y-%m-%d")
    city = next(v for k, v in BENCHES.items() if bench_folder.startswith(k))
    cases, problems, all_ids = [], [], 0
    head = dict(Judges="", Bench_Type="", Seat=city, Court_Room=None)
    section, serial, current, reading_judges, judges = "", None, None, False, []

    try:
        doc = pdfplumber.open(path)
        pages = list(doc.pages)
    except Exception as e:
        raise ParseError(f"PDF khul nahi saki: {e}")
    with doc:
        for pno, page in enumerate(pages, 1):
            words = [(w["x0"], w["top"], w["x1"], w["bottom"], w["text"]) for w in page.extract_words()]
            tables = []
            for t in page.find_tables():
                txt = " | ".join(ws(" ".join(c for c in row[1:] if c)) for row in t.extract()
                                 if row and row[0] and "CMA" in str(row[0]).upper())
                if txt:
                    tables.append((t.bbox, txt))
            inside = lambda w: any(b[0] - 1 <= w[0] and w[2] <= b[2] + 1 and b[1] - 1 <= w[1] and w[3] <= b[3] + 1
                                   for b, _ in tables)
            rows = lines_of([w for w in words if not inside(w)])
            all_ids += len(ID.findall(" ".join(text_of([x for x in r if x[0] < LEFT_X]) for _, r in rows)))
            page_cases, i = [], 0
            while i < len(rows):
                y, r = rows[i]
                i += 1
                t = text_of(r)
                if FOOTER.match(t) or COURT_HEADER.match(t):
                    continue
                mm = re.search(r"For\s+(.+?)\s+dated\s+(.+)", t)
                if mm or re.search(r"Cause List No", t):
                    current = None
                    if mm:
                        head, judges, reading_judges = dict(head, Bench_Type=ws(mm.group(1)), Judges="", Court_Room=None), [], True
                        d = re.search(r"\d{1,2} \w{3} \d{4}", mm.group(2))
                        if d and datetime.strptime(d.group(), "%d %b %Y") != day:
                            problems.append(f"p{pno}: PDF ki date file name se mukhtalif")
                    else:
                        s = re.search(r"\bat\s+(.+)", t)
                        head = dict(head, Seat=ws(s.group(1)) if s else city)
                    continue
                if HEADING.match(t):
                    section, current, reading_judges = t, None, False
                    continue
                lt, rt = text_of([w for w in r if w[0] < LEFT_X]), [w for w in r if w[0] >= LEFT_X]
                case, cma = CASE.match(lt), CMA.match(lt)
                if not case and not cma and SERIAL_ONLY.match(lt) and "Years" not in lt and i < len(rows):
                    nxt = text_of([w for w in rows[i][1] if w[0] < LEFT_X])      # case number do lines mein
                    joined = CASE.match(lt + ("" if lt.endswith("-") else " ") + nxt)
                    if joined and not CASE.match(nxt):
                        case, r2 = joined, [w for w in rows[i][1] if w[0] >= LEFT_X]
                        rows[i] = (rows[i][0], r2) if r2 else (rows[i][0], [(LEFT_X, LEFT_X, "")])
                if reading_judges and not case and not cma:
                    jt = text_of([w for w in r if w[0] < ROOM_X])
                    room = re.search(r"(\d+)\s*$", text_of([w for w in r if w[0] >= ROOM_X]))
                    if room:
                        head = dict(head, Court_Room=int(room.group(1)))
                    jt = re.sub(r"^Before\s*:?\s*|HON'?BLE\s+|(?<!CHIEF )JUSTICE\s+|^:\s*", "", jt).strip()
                    if jt and re.fullmatch(r"[A-Z .&'()-]+", jt):
                        judges.append(jt)
                        joined = ws(re.sub(r"\s*&\s*", " & ", " ".join(judges))).strip(" &")
                        head = dict(head, Judges=joined)
                    continue
                reading_judges = False
                waiting = current is not None and current["_cma"] and not re.search(r"-\s?\d+/\d{4}", " ".join(current["_left"]))
                if case and waiting and not case.group(1):
                    current["_left"].append(lt)                                 # "CMA ... In : CP-12/2019"
                elif case or cma:
                    g = case or cma
                    if g.group(1):
                        serial = int(g.group(1))
                    current = dict(City=city, Date=day, **head, Section=section, Sr_No=serial,
                                   Is_Connected=not g.group(1), Case_No=ws(g.group(2)) if case else "",
                                   Source_File=path.name, Page=pno, _y=y, _cma=bool(cma) or None,
                                   _left=[g.group(3) if case else g.group(2)], _right=[], _cmas=[])
                    page_cases.append(current)
                elif NOISE.match(lt):
                    lt = ""
                elif lt and current is not None:
                    current["_left"].append(lt)
                elif lt:
                    problems.append(f"p{pno}: case se pehle line: {lt[:50]}")
                rt = [w for w in rt if not re.fullmatch(r"\d?", w[2])]
                if rt and current is not None:
                    current["_right"].append((y, rt))
            for b, txt in tables:                                  # CMA table apne se oopar wale case ki hai
                above = [c for c in page_cases if c["_y"] <= b[1] + 2]
                target = above[-1] if above else (cases[-1] if cases else None)
                if target is not None and "_cmas" in target:
                    target["_cmas"].append(txt)
            cases += page_cases

    cases = [finish_case(c) for c in cases]
    check(cases, all_ids, problems)
    return cases


def check(cases, all_ids, problems):
    """Andazay se data save karne se behtar hai ke PDF rok di jaye."""
    if problems:
        raise ParseError("; ".join(problems[:3]))
    if not cases and all_ids:
        raise ParseError("Case ID hain lekin case nahi mile")
    with_id = sum(bool(c["Case_ID"]) for c in cases)
    if with_id != all_ids:
        raise ParseError(f"PDF mein {all_ids} Case ID hain, {with_id} cases mein lage")
    for c in cases:
        where = f"p{c['Page']} {c['Case_No'] or '(number nahi)'}"
        if not re.search(r"-\s?\d+/\d{4}$", c["Case_No"]):
            raise ParseError(f"{where}: case number nahi mila")
        if not c["Judges"] or re.search(r"\d|\bFOR\b", c["Judges"]):
            raise ParseError(f"{where}: judge ka naam durust nahi")
        if not c["Section"]:
            raise ParseError(f"{where}: section nahi mila")
        if not c["Petitioner"] or not c["Respondent"]:
            raise ParseError(f"{where}: petitioner ya respondent khali")
        for side in ("Petitioner", "Respondent"):
            if TITLE.search(c[side]) or ID.search(c[side]) or re.search(r"\svs\s", c[side]):
                raise ParseError(f"{where}: {side} mein doosra text mil gaya")
        if ID.search(c["Case_Type"]) or re.search(r"-\d+/\d{4}", c["Case_Type"]):
            raise ParseError(f"{where}: do cases mil gaye")
