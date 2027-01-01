"""Bounded Vietnamese routing. Never infer write commands from free text."""

import re
import unicodedata


def normalize(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return " ".join(
        re.findall(
            "[a-z0-9]+", "".join(c for c in plain if not unicodedata.combining(c))
        )
    )


def intent_for(text: str, previous: list[str | int]) -> list[str | int]:
    q = normalize(text)
    q = re.sub(
        r"^(?:ban )?(?:giup toi|cho (?:toi|minh|em) (?:biet|xem)|vui long|lam on) ",
        "",
        q,
    )
    q = re.sub(r" (?:nhe|voi|giup toi|di|a)$", "", q)
    q = re.sub(r"\b(?:minh|em|to)\b", "toi", q)
    q = re.sub(
        r"\b(?:tre han|qua deadline|tre sla|cham han|vuot han|overdue)\b", "qua han", q
    )
    prev = str(previous[0]) if previous else ""
    resume = re.fullmatch(
        r"(?:quay lai|tro lai|xem lai) (sla|ticket|yeu cau|cong viec|tai san|thiet bi|tai cong viec|phe duyet)",
        q,
    )
    if resume:
        target = {
            "sla": "sla",
            "ticket": "tickets",
            "yeu cau": "tickets",
            "cong viec": "next",
            "tai san": "assets",
            "thiet bi": "assets",
            "tai cong viec": "load",
            "phe duyet": "approvals",
        }
        return ["resume", target[resume[1]]]
    if (
        q in ("xem lai", "lam moi", "cap nhat lai", "con bay gio", "hien gio thi sao")
        and prev
    ):
        return previous.copy()
    if q in ("tat ca", "bo loc", "xem tat ca", "hien tat ca") and prev:
        return [{"dispatch": "sla", "overdue": "tickets"}.get(prev, prev), ""]
    if q in (
        "ai co the xu ly",
        "ai xu ly duoc",
        "giao cho ai",
        "de xuat dieu phoi",
        "de xuat phan cong",
        "de xuat phan cong cho nguoi phu hop nhat",
    ):
        return (
            ["dispatch", previous[1]]
            if prev in ("sla", "dispatch")
            else ["clarify", ""]
        )
    follow = re.sub(r"^(?:chi xem|chi hien|chi|loc|xem rieng|con|xem) ", "", q)
    follow = follow.removesuffix(" thi sao")
    if q in ("con bao hanh", "con trong"):
        follow = q
    if prev in ("tickets", "overdue", "next"):
        if re.fullmatch("p ?[1-4]", follow):
            return [prev, follow.replace(" ", "").upper()]
        if follow in ("qua han", "nhung cai qua han", "ticket qua han", "viec qua han"):
            return ["next", "late"] if prev == "next" else ["overdue", ""]
        if prev == "next" and follow in ("dang lam", "dang thuc hien", "san sang"):
            return ["next", "Ready" if follow == "san sang" else "In Progress"]
    if prev == "load" and follow in (
        "qua tai",
        "nguoi qua tai",
        "con trong",
        "nguoi con trong",
    ):
        return ["load", "free" if "trong" in follow else "over"]
    if prev == "assets" and follow in (
        "con bao hanh",
        "het bao hanh",
        "da het bao hanh",
        "chua ro",
        "bao hanh",
    ):
        return [
            "assets",
            {"con bao hanh": "valid", "chua ro": "unknown", "bao hanh": ""}.get(
                follow, "expired"
            ),
        ]
    if any(x in q for x in ("qua han", "sla")) and any(
        w in q for w in ("hom qua", "tuan", "thang", "nam truoc")
    ):
        return ["clarify", ""]
    mine = "cua toi" in q or q.startswith(("toi co ", "toi dang co ", "toi con "))
    if "qua han" in q and mine:
        return ["overdue", ""]
    if (
        "qua han" in q
        and any(w in q for w in ("ticket", "yeu cau", "sla", "bao nhieu", "may phieu"))
    ) or (
        "sla" in q
        and any(
            w in q
            for w in ("tong quan", "hom nay", "tinh hinh", "thong ke", "hien tai")
        )
    ):
        match = re.search(r"(?:nhom|danh muc) (.+?)(?: qua han| hom nay|$)", q)
        return ["sla", match[1] if match else ""]
    if re.search(
        r"(?:cong viec|viec|task|nhiem vu) (?:tiep|ke tiep|cua toi|duoc giao|nao truoc|gi truoc)",
        q,
    ) or re.search(
        r"toi (?:nen |can |phai )?(?:lam|xu ly) (?:gi|viec gi|viec nao|task nao)(?: tiep| truoc| hom nay| bay gio)",
        q,
    ):
        return ["next", ""]
    if mine and any(w in q for w in ("ticket", "yeu cau", "phieu ho tro")):
        return ["tickets", ""]
    if (mine or "bao hanh" in q or "duoc giao" in q) and any(
        w in q for w in ("tai san", "thiet bi", "may tinh", "laptop", "may cua toi")
    ):
        return ["assets", ""]
    if any(
        w in q
        for w in (
            "cho duyet",
            "cho phe duyet",
            "can duyet",
            "can phe duyet",
            "chua duyet",
        )
    ):
        return ["approvals", ""]
    if any(
        w in q
        for w in (
            "qua tai",
            "tai cong viec",
            "ai con trong",
            "cong suat hom nay",
            "ai dang ranh",
        )
    ):
        return ["load", "free" if "ranh" in q or "con trong" in q else ""]
    if prev in ("sla", "dispatch"):
        match = re.fullmatch(
            r"(?:chi xem|loc|xem rieng|con) (?:nhom |danh muc )?(.+)", q
        )
        if match:
            return ["sla", match[1].removesuffix(" thi sao")]
    if any(
        x in q
        for x in (
            "tong quan he thong",
            "bao nhieu tai khoan",
            "thong ke tai khoan",
            "chinh sach tu dong",
            "chinh sach dieu phoi",
        )
    ):
        return ["admin", ""]
    if "han muc ai" in q or "quota ai" in q:
        return ["metric", "MET22"]
    return []
