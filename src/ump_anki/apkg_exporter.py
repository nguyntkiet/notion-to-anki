from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from typing import Sequence

from schemas.models import (
    BLOOM_LEVEL_TO_ANKI_TAG,
    CLOZE_COLUMNS,
    CLOZE_NOTETYPE,
    MCQ_COLUMNS,
    MCQ_NOTETYPE,
)
from .qa_validator import extract_bloom_level_from_text

# ID khớp chính xác với Note Type trên Anki của người dùng (trích xuất vào rules/anki_models.json)
MCQ_MODEL_ID = 1777049034393
CLOZE_MODEL_ID = 1777002347857

CLOZE_INDEX_RE = re.compile(r"\{\{c([1-9]\d*)::")
IMG_SRC_RE = re.compile(r'<img\s+[^>]*src=["\']([^"\']+)["\']', re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<[^>]+>")


def _load_anki_models_config() -> dict:
    candidates = [
        Path.cwd() / "rules/anki_models.json",
        Path(__file__).resolve().parents[2] / "rules/anki_models.json",
    ]
    for cand in candidates:
        if cand.is_file():
            return json.loads(cand.read_text(encoding="utf-8"))
    return {}


DEFAULT_CSS = """.card {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
  font-size: 17px;
  line-height: 1.5;
  text-align: left;
  color: #1f2937;
  background-color: #ffffff;
  padding: 16px;
}
.cloze {
  font-weight: bold;
  color: #0369a1;
}
.mcq-options {
  margin-top: 12px;
}
.mcq-opt {
  margin: 6px 0;
  padding: 6px 10px;
  border-radius: 6px;
  background: #f8fafc;
}
.meta-source {
  margin-top: 12px;
  font-size: 13px;
  color: #64748b;
}
img {
  max-width: 100%;
  height: auto;
  margin: 10px 0;
}
"""


def _field_checksum(first_field: str) -> int:
    plain = HTML_TAG_RE.sub("", first_field).strip()
    digest = hashlib.sha1(plain.encode("utf-8")).hexdigest()[:8]
    return int(digest, 16)


def _strip_html(text: str) -> str:
    return HTML_TAG_RE.sub("", text).strip()


def _build_models_json(deck_id: int, now_sec: int) -> dict:
    cfg = _load_anki_models_config()

    def _make_flds(cols: list[str]) -> list[dict]:
        return [
            {
                "name": col,
                "ord": idx,
                "sticky": False,
                "rtl": False,
                "font": "Arial",
                "size": 20,
                "description": "",
                "plainText": False,
                "collapsed": False,
                "excludeFromSearch": False,
                "id": None,
                "tag": None,
                "preventDeletion": False,
            }
            for idx, col in enumerate(cols)
        ]

    mcq_cfg = cfg.get("mcq", {})
    mcq_id = int(mcq_cfg.get("id", MCQ_MODEL_ID))
    mcq_name = mcq_cfg.get("name", MCQ_NOTETYPE)
    mcq_flds = mcq_cfg.get("fields", MCQ_COLUMNS)
    mcq_css = mcq_cfg.get("css", DEFAULT_CSS)
    mcq_mod = int(mcq_cfg.get("mtime_secs", now_sec))
    mcq_tmpls_raw = mcq_cfg.get("templates") or [
        {
            "ord": 0,
            "name": "Card 1",
            "qfmt": (
                '<div class="question">{{Question}}</div>'
                "{{#image}}<div class=\"media\">{{image}}</div>{{/image}}"
                '<div class="mcq-options">'
                '<div class="mcq-opt"><b>A.</b> {{A}}</div>'
                '<div class="mcq-opt"><b>B.</b> {{B}}</div>'
                '<div class="mcq-opt"><b>C.</b> {{C}}</div>'
                '<div class="mcq-opt"><b>D.</b> {{D}}</div>'
                '{{#E}}<div class="mcq-opt"><b>E.</b> {{E}}</div>{{/E}}'
                "</div>"
            ),
            "afmt": (
                "{{FrontSide}}<hr id=\"answer\">"
                '<div><b>Đáp án đúng: {{Correct_answer}}</b></div>'
                '<div style="margin-top:8px;">{{explanation}}</div>'
                '<div class="meta-source">Nguồn: {{source}}</div>'
                '{{#my note}}<div style="margin-top:8px;"><i>{{my note}}</i></div>{{/my note}}'
            ),
        }
    ]

    clz_cfg = cfg.get("cloze", {})
    clz_id = int(clz_cfg.get("id", CLOZE_MODEL_ID))
    clz_name = clz_cfg.get("name", CLOZE_NOTETYPE)
    clz_flds = clz_cfg.get("fields", CLOZE_COLUMNS)
    clz_css = clz_cfg.get("css", DEFAULT_CSS)
    clz_mod = int(clz_cfg.get("mtime_secs", now_sec))
    clz_tmpls_raw = clz_cfg.get("templates") or [
        {
            "ord": 0,
            "name": "Cloze",
            "qfmt": '<div>{{cloze:Cau hoi}}</div>{{#Image}}<div class="media">{{Image}}</div>{{/Image}}',
            "afmt": (
                '<div>{{cloze:Cau hoi}}</div>'
                '{{#Image}}<div class="media">{{Image}}</div>{{/Image}}'
                '<hr id="answer"><div><b>Đáp án:</b> {{Dap an}}</div>'
                '{{#Clinical_Note}}<div><b>Lâm sàng:</b> {{Clinical_Note}}</div>{{/Clinical_Note}}'
                '{{#Giai thich}}<div><b>Giải thích:</b> {{Giai thich}}</div>{{/Giai thich}}'
                '{{#Co che}}<div><b>Cơ chế:</b> {{Co che}}</div>{{/Co che}}'
                '{{#note}}<hr><div>{{note}}</div>{{/note}}'
                '<div class="meta-source">Nguồn: {{Source}}</div>'
            ),
        }
    ]

    def _format_tmpls(raw_list: list[dict]) -> list[dict]:
        return [
            {
                "name": t["name"],
                "ord": t.get("ord", idx),
                "qfmt": t["qfmt"],
                "afmt": t["afmt"],
                "bqfmt": "",
                "bafmt": "",
                "did": None,
                "bfont": "",
                "bsize": 0,
            }
            for idx, t in enumerate(raw_list)
        ]

    common_latex_pre = (
        "\\documentclass[12pt]{article}\n\\special{papersize=3in,5in}\n"
        "\\usepackage[utf8]{inputenc}\n\\usepackage{amssymb,amsmath}\n"
        "\\pagestyle{empty}\n\\setlength{\\parindent}{0in}\n\\begin{document}\n"
    )

    return {
        str(mcq_id): {
            "id": mcq_id,
            "name": mcq_name,
            "type": 0,
            "mod": mcq_mod,
            "usn": -1,
            "sortf": 0,
            "did": deck_id,
            "tmpls": _format_tmpls(mcq_tmpls_raw),
            "flds": _make_flds(mcq_flds),
            "css": mcq_css,
            "latexPre": common_latex_pre,
            "latexPost": "\\end{document}",
            "latexsvg": False,
            "req": [[0, "any", [1]]],
        },
        str(clz_id): {
            "id": clz_id,
            "name": clz_name,
            "type": 1,
            "mod": clz_mod,
            "usn": -1,
            "sortf": 0,
            "did": deck_id,
            "tmpls": _format_tmpls(clz_tmpls_raw),
            "flds": _make_flds(clz_flds),
            "css": clz_css,
            "latexPre": common_latex_pre,
            "latexPost": "\\end{document}",
            "latexsvg": False,
            "req": [[0, "any", [1]]],
        },
    }


def _parse_tsv_notes(tsv_path: Path) -> list[tuple[int, list[str]]]:
    """Đọc tệp .tsv chuẩn Anki và trả về danh sách (model_id, field_values)."""
    raw_lines = [
        ln for ln in tsv_path.read_text(encoding="utf-8").splitlines() if ln.strip() != ""
    ]
    notetype = ""
    columns: list[str] = []
    data_lines: list[str] = []
    for line in raw_lines:
        if line.startswith("#") and not data_lines:
            if line.startswith("#notetype:"):
                notetype = line.split(":", 1)[1].strip()
            elif line.startswith("#columns:"):
                columns = line.split(":", 1)[1].split("\t")
        else:
            data_lines.append(line)

    if notetype == MCQ_NOTETYPE or len(columns) == len(MCQ_COLUMNS):
        model_id = MCQ_MODEL_ID
        expected_cols = MCQ_COLUMNS
    elif notetype == CLOZE_NOTETYPE or len(columns) == len(CLOZE_COLUMNS):
        model_id = CLOZE_MODEL_ID
        expected_cols = CLOZE_COLUMNS
    else:
        raise ValueError(f"Không nhận diện được Note Type trong tệp TSV: {tsv_path}")

    notes: list[tuple[int, list[str]]] = []
    for line in data_lines:
        parts = line.split("\t")
        if len(parts) != len(expected_cols):
            raise ValueError(
                f"Dòng trong {tsv_path} có {len(parts)} cột, yêu cầu đúng {len(expected_cols)} cột."
            )
        notes.append((model_id, parts))
    return notes


def _init_anki_sqlite(db_path: Path, deck_id: int, deck_name: str, now_sec: int) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE col (
            id integer PRIMARY KEY,
            crt integer NOT NULL,
            mod integer NOT NULL,
            scm integer NOT NULL,
            ver integer NOT NULL,
            dty integer NOT NULL,
            usn integer NOT NULL,
            ls integer NOT NULL,
            conf text NOT NULL,
            models text NOT NULL,
            decks text NOT NULL,
            dconf text NOT NULL,
            tags text NOT NULL
        );
        CREATE TABLE notes (
            id integer PRIMARY KEY,
            guid text NOT NULL,
            mid integer NOT NULL,
            mod integer NOT NULL,
            usn integer NOT NULL,
            tags text NOT NULL,
            flds text NOT NULL,
            sfld integer NOT NULL,
            csum integer NOT NULL,
            flags integer NOT NULL,
            data text NOT NULL
        );
        CREATE TABLE cards (
            id integer PRIMARY KEY,
            nid integer NOT NULL,
            did integer NOT NULL,
            ord integer NOT NULL,
            mod integer NOT NULL,
            usn integer NOT NULL,
            type integer NOT NULL,
            queue integer NOT NULL,
            due integer NOT NULL,
            ivl integer NOT NULL,
            factor integer NOT NULL,
            reps integer NOT NULL,
            lapses integer NOT NULL,
            left integer NOT NULL,
            odue integer NOT NULL,
            odid integer NOT NULL,
            flags integer NOT NULL,
            data text NOT NULL
        );
        CREATE TABLE revlog (
            id integer PRIMARY KEY,
            cid integer NOT NULL,
            usn integer NOT NULL,
            ease integer NOT NULL,
            ivl integer NOT NULL,
            lastIvl integer NOT NULL,
            factor integer NOT NULL,
            time integer NOT NULL,
            type integer NOT NULL
        );
        CREATE TABLE graves (
            usn integer NOT NULL,
            oid integer NOT NULL,
            type integer NOT NULL
        );
        CREATE INDEX ix_notes_usn ON notes (usn);
        CREATE INDEX ix_cards_usn ON cards (usn);
        CREATE INDEX ix_revlog_usn ON revlog (usn);
        CREATE INDEX ix_cards_nid ON cards (nid);
        CREATE INDEX ix_cards_sched ON cards (did, queue, due);
        CREATE INDEX ix_revlog_cid ON revlog (cid);
        CREATE INDEX ix_notes_csum ON notes (csum);
        """
    )

    conf = {
        "nextPos": 1,
        "estTimes": True,
        "activeDecks": [deck_id],
        "sortType": "noteFld",
        "timeLim": 0,
        "sortBackwards": False,
        "addToCur": True,
        "curDeck": deck_id,
        "newBury": True,
        "newSpread": 0,
        "dueCounts": True,
        "curModel": str(MCQ_MODEL_ID),
        "collapseTime": 1200,
    }
    decks = {
        "1": {
            "id": 1,
            "mod": 0,
            "name": "Default",
            "usn": 0,
            "lrnToday": [0, 0],
            "revToday": [0, 0],
            "newToday": [0, 0],
            "timeToday": [0, 0],
            "collapsed": False,
            "browserCollapsed": False,
            "desc": "",
            "dyn": 0,
            "conf": 1,
            "extendNew": 10,
            "extendRev": 50,
        },
        str(deck_id): {
            "id": deck_id,
            "mod": now_sec,
            "name": deck_name,
            "usn": -1,
            "lrnToday": [0, 0],
            "revToday": [0, 0],
            "newToday": [0, 0],
            "timeToday": [0, 0],
            "collapsed": False,
            "browserCollapsed": False,
            "desc": "Generated by ump-notion-to-anki",
            "dyn": 0,
            "conf": 1,
            "extendNew": 10,
            "extendRev": 50,
        },
    }
    dconf = {
        "1": {
            "id": 1,
            "mod": 0,
            "name": "Default",
            "usn": 0,
            "maxTaken": 60,
            "autoplay": True,
            "timer": 0,
            "replayq": True,
            "new": {"bury": True, "delays": [1, 10], "initialFactor": 2500, "ints": [1, 4, 7], "order": 1, "perDay": 20},
            "rev": {"bury": True, "ease4": 1.3, "fuzz": 0.05, "ivlFct": 1, "maxIvl": 36500, "minSpace": 1, "perDay": 200},
            "lapse": {"delays": [10], "leechAction": 0, "leechFails": 8, "minInt": 1, "mult": 0},
        }
    }
    models = _build_models_json(deck_id, now_sec)

    cur.execute(
        "INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, -1, 0, ?, ?, ?, ?, '{}')",
        (
            now_sec,
            now_sec * 1000,
            now_sec * 1000,
            json.dumps(conf),
            json.dumps(models),
            json.dumps(decks),
            json.dumps(dconf),
        ),
    )
    conn.commit()
    return conn


def export_apkg_from_tsv(
    tsv_paths: Sequence[str | Path],
    media_dir: str | Path | None,
    apkg_path: str | Path,
    deck_name: str = "UMP Notion Deck",
) -> Path:
    """
    Xuất trực tiếp một hoặc nhiều tệp .tsv (MCQ - KIET / Cloze card - KIET) kèm ảnh trong `media_dir`
    thành gói `.apkg` hoàn chỉnh để nhập 1 lần vào Anki.
    """
    notes: list[tuple[int, list[str]]] = []
    for p in tsv_paths:
        notes.extend(_parse_tsv_notes(Path(p)))

    if not notes:
        raise ValueError("Không có thẻ nào trong tệp TSV để xuất ra .apkg.")

    now_sec = int(time.time())
    base_id = int(time.time() * 1000)
    deck_id = int(hashlib.sha1(deck_name.encode("utf-8")).hexdigest()[:10], 16)
    if deck_id <= 1:
        deck_id = 1700000009999

    out_apkg = Path(apkg_path)
    out_apkg.parent.mkdir(parents=True, exist_ok=True)

    # Chỉ thu thập các ảnh thực sự được tham chiếu trong thẻ (tránh đóng gói nhầm file rác hoặc ảnh thừa)
    referenced_media: set[str] = set()
    for _, fields in notes:
        for fld in fields:
            for match in IMG_SRC_RE.finditer(fld):
                referenced_media.add(match.group(1).strip())

    media_files: list[Path] = []
    if media_dir and referenced_media:
        m_dir = Path(media_dir)
        if m_dir.is_dir():
            media_files = sorted(
                f for f in m_dir.iterdir() if f.is_file() and f.name in referenced_media
            )

    with tempfile.TemporaryDirectory(prefix="ump_apkg_") as tmp:
        db_path = Path(tmp) / "collection.anki2"
        conn = _init_anki_sqlite(db_path, deck_id, deck_name, now_sec)
        try:
            cur = conn.cursor()
            card_seq = 0
            seen_guids: set[str] = set()
            for note_idx, (model_id, fields) in enumerate(notes):
                nid = base_id + note_idx
                card_id_tag = fields[0].strip() or f"note_{note_idx + 1}"
                guid_seed = f"{deck_name}:{model_id}:{card_id_tag}"
                guid = hashlib.sha1(guid_seed.encode("utf-8")).hexdigest()[:10]
                if guid in seen_guids:
                    guid = hashlib.sha1(f"{guid_seed}:{note_idx}".encode("utf-8")).hexdigest()[:10]
                seen_guids.add(guid)
                flds_joined = "\x1f".join(fields)
                sfld = _strip_html(fields[0])
                csum = _field_checksum(fields[0])

                # Tự động gắn Anki tag theo bậc nhận thức Bloom (VD: ' bloom::4_van_dung_cao ') để lọc ôn thi nhanh
                exp_text = fields[6] if model_id == CLOZE_MODEL_ID and len(fields) > 6 else (
                    fields[8] if len(fields) > 8 else ""
                )
                bloom_lv = extract_bloom_level_from_text(exp_text)
                anki_tags_str = f" {BLOOM_LEVEL_TO_ANKI_TAG[bloom_lv]} " if bloom_lv else ""

                cur.execute(
                    "INSERT INTO notes VALUES (?, ?, ?, ?, -1, ?, ?, ?, ?, 0, '')",
                    (nid, guid, model_id, now_sec, anki_tags_str, flds_joined, sfld, csum),
                )

                if model_id == CLOZE_MODEL_ID:
                    cloze_ords = sorted({int(m) - 1 for m in CLOZE_INDEX_RE.findall(fields[1])})
                    if not cloze_ords:
                        cloze_ords = [0]
                else:
                    cloze_ords = [0]

                for ord_idx in cloze_ords:
                    cid = base_id + 100000 + card_seq
                    card_seq += 1
                    cur.execute(
                        "INSERT INTO cards VALUES (?, ?, ?, ?, ?, -1, 0, 0, ?, 0, 0, 0, 0, 0, 0, 0, 0, '')",
                        (cid, nid, deck_id, ord_idx, now_sec, card_seq),
                    )
            conn.commit()
        finally:
            conn.close()

        media_map = {str(idx): img.name for idx, img in enumerate(media_files)}
        with zipfile.ZipFile(out_apkg, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_path, arcname="collection.anki2")
            zf.writestr("media", json.dumps(media_map, ensure_ascii=False))
            for idx, img in enumerate(media_files):
                zf.write(img, arcname=str(idx))

    return out_apkg
