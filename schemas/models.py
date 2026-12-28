from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CLOZE_NOTETYPE = "Cloze card - KIET"
CLOZE_COLUMNS: list[str] = [
    "id",
    "Cau hoi",
    "Dap an",
    "Clinical_Note",
    "Image",
    "Source",
    "Giai thich",
    "Co che",
    "note",
    "my note",
]

MCQ_NOTETYPE = "MCQ - KIET"
MCQ_COLUMNS: list[str] = [
    "id",
    "Question",
    "A",
    "B",
    "C",
    "D",
    "E",
    "Correct_answer",
    "explanation",
    "image",
    "source",
    "my note",
]

CLOZE_SYNTAX_RE = re.compile(r"\{\{c[1-9]\d*::.+?\}\}", re.DOTALL)
OPTION_PREFIX_RE = re.compile(r"^\s*[A-Ea-e]\s*[\.\)\:\-]\s+")
YEAR_SEGMENT_RE = re.compile(r"^y\d+$", re.IGNORECASE)


def _slug_compact_ascii(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", text)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", ascii_only.lower())


def build_card_id_prefix(deck_or_module: str) -> str:
    """
    Chuyển tên deck/module thành tiền tố ID chuẩn:
    VD: 'Y3::Nội tiết::thuốc tuyến giáp' -> 'noitiet_thuoctuyengiap'
    (tự động loại bỏ phân cấp năm học như Y1, Y2, Y3...).
    """
    raw_parts = [p.strip() for p in re.split(r"::|>|/", deck_or_module) if p.strip()]
    kept = [p for p in raw_parts if not YEAR_SEGMENT_RE.match(p)]
    slugs = [_slug_compact_ascii(p) for p in kept]
    slugs = [s for s in slugs if s]
    return "_".join(slugs) if slugs else "ump"


def format_card_id(deck_or_module: str, index: int) -> str:
    """Sinh mã thẻ dạng `<mon>_<bai>_<NNN>`, ví dụ `noitiet_thuoctuyengiap_001`."""
    return f"{build_card_id_prefix(deck_or_module)}_{index:03d}"


class HandwrittenNoteItem(BaseModel):
    """Một ghi chú viết tay hoặc gõ thêm trên slide kèm liên kết tới nội dung gốc."""

    text: str = Field(..., description="Nội dung chữ viết tay trích xuất nguyên văn")
    color: str = Field(default="", description="Màu mực: red, blue, black, ...")
    linked_to: str = Field(
        default="", description="Đối tượng chữ/hình/bảng trên slide mà nét ghi trỏ hoặc nối vào"
    )
    intent: str = Field(
        default="bo_sung_trong_tam",
        description="Mục đích: bo_sung_trong_tam, giai_nghia_viet_tat, ngoai_le_bay_thi, canh_bao_tdp, dinh_chinh_slide, ung_dung_lam_sang",
    )


class EmphasisSignalItem(BaseModel):
    """Tín hiệu nhấn mạnh thị giác trên slide (highlight, gạch chân, khoanh tròn, dấu *)."""

    signal_type: str = Field(
        ..., description="Loại tín hiệu: highlight_yellow, highlight_orange, underline_red, circle_red, star, arrow"
    )
    target: str = Field(..., description="Nội dung hoặc vùng trên slide được nhấn mạnh")


class UncertaintyFlagItem(BaseModel):
    """Điểm chữ viết tay mờ, ký hiệu chưa rõ hoặc ô bỏ ngỏ cần người học xác nhận."""

    slide_number: int = Field(..., description="Số trang slide")
    raw_region: str = Field(..., description="Vị trí vùng ghi chú trên slide")
    ambiguous_text: str = Field(..., description="Phần chữ chưa chắc chắn (đánh dấu [?])")
    resolution_hint: str = Field(
        default="", description="Gợi ý đối chiếu với slide khác nếu có; tuyệt đối không tự bịa"
    )


BloomLevel = Literal["remember", "understand", "apply", "analyze"]
DifficultyMode = Literal["all", "foundation", "clinical", "high_order"]
SlideRole = Literal[
    "content",
    "learning_objectives",
    "take_home_summary",
    "clicker_question",
    "visual_diagram_only",
    "supplemental_appendix",
]

BLOOM_BADGE_TO_LEVEL: dict[str, BloomLevel] = {
    "ghi nhớ": "remember",
    "nhớ": "remember",
    "remember": "remember",
    "thông hiểu": "understand",
    "hiểu": "understand",
    "understand": "understand",
    "vận dụng": "apply",
    "apply": "apply",
    "vận dụng cao": "analyze",
    "phân tích": "analyze",
    "analyze": "analyze",
}

BLOOM_LEVEL_TO_ANKI_TAG: dict[BloomLevel, str] = {
    "remember": "bloom::1_ghi_nho",
    "understand": "bloom::2_thong_hieu",
    "apply": "bloom::3_van_dung",
    "analyze": "bloom::4_van_dung_cao",
}


class SlideIRItem(BaseModel):
    """Biểu diễn trung gian có trọng số (Weighted Slide IR) của 1 slide."""

    slide_number: int = Field(..., description="Số thứ tự trang slide (1-indexed)")
    title: str = Field(default="", description="Tiêu đề slide")
    slide_role: SlideRole = Field(
        default="content",
        description="Vai trò của slide: content, learning_objectives, take_home_summary, clicker_question, visual_diagram_only, supplemental_appendix",
    )
    printed_content: list[str] = Field(
        default_factory=list, description="Nội dung chữ in, bảng biểu, nhãn hình gốc trên slide"
    )
    handwritten_notes: list[HandwrittenNoteItem] = Field(default_factory=list)
    emphasis_signals: list[EmphasisSignalItem] = Field(default_factory=list)
    cross_slide_links: list[str] = Field(
        default_factory=list, description="Liên kết ý giữa slide này với slide khác"
    )
    uncertainty_flags: list[UncertaintyFlagItem] = Field(default_factory=list)


class SlideIRBatchResult(BaseModel):
    """Kết quả Lớp 2: hợp nhất ngữ nghĩa từ slide in + ghi chú viết tay."""

    module_tag: str
    slides: list[SlideIRItem] = Field(default_factory=list)


class AtomicKnowledgeUnit(BaseModel):
    """Một đơn vị kiến thức nguyên tử trích xuất từ văn bản, slide hoặc hình ảnh."""

    aku_id: str = Field(..., description="Mã AKU duy nhất, ví dụ AKU_001")
    section_breadcrumb: str = Field(
        ..., description="Đường dẫn nguồn trong Notion/Slide: TenFile > H1 > H2"
    )
    category: Literal[
        "dinh_nghia_phan_loai",
        "giai_phau_mo_hoc_gpb",
        "co_che_sinh_ly_benh_sinh",
        "duoc_ly_pk_pd",
        "lam_sang_cls_nguong_cat",
        "so_sanh_phan_biet",
        "hinh_anh_do_thi",
    ]
    fact_summary: str = Field(
        ..., description="Nội dung kiến thức nguyên bản từ Notion/Slide (chữ và/hoặc ảnh)"
    )
    from_image: bool = Field(
        default=False, description="True nếu kiến thức trích xuất từ hình ảnh hoặc slide render"
    )
    source_images: list[str] = Field(
        default_factory=list, description="Danh sách tên ảnh chuẩn hóa liên quan"
    )
    suggested_ump_pattern: str = Field(
        ..., description="Mô hình câu hỏi phù hợp nhất (1 trong 10 mô hình UMP kèm gợi ý kỹ thuật nhiễu)"
    )
    bloom_level: BloomLevel = Field(
        default="remember",
        description="Bậc nhận thức chính: remember (Ghi nhớ), understand (Thông hiểu), apply (Vận dụng), analyze (Vận dụng cao)",
    )
    target_bloom_levels: list[BloomLevel] = Field(
        default_factory=list,
        description="Danh sách bậc cần sinh thẻ (hỗ trợ Phủ kép 2 lớp cho P0_special/P1_core, VD: ['remember', 'apply'])",
    )
    slide_number: int | None = Field(
        default=None, description="Số trang slide nguồn (nếu đầu vào là slide PDF)"
    )
    cross_slide_refs: list[int] = Field(
        default_factory=list,
        description="Các trang slide liên quan dùng để nối ngữ cảnh tổng hợp xuyên slide",
    )
    is_clicker_anchor: bool = Field(
        default=False,
        description="True nếu AKU xuất phát từ câu hỏi Clicker/lượng giá của giảng viên trên slide",
    )
    origin: Literal["slide_text", "slide_image", "handwritten", "combined"] | None = Field(
        default=None, description="Nguồn gốc chi tiết trên slide"
    )
    salience_tier: Literal["P0_special", "P1_core", "P2_detail"] | None = Field(
        default=None, description="Mức độ ưu tiên/chi tiết đặc biệt trên slide"
    )
    detail_tags: list[str] = Field(
        default_factory=list,
        description="Nhãn chi tiết đặc biệt: ngoai_le, con_so_nguong_cat, bay_thi, co_che_nhan_qua, so_sanh_phan_biet, hinh_anh_do_thi, viet_tat",
    )
    uncertainty_note: str = Field(
        default="", description="Ghi chú nếu AKU liên quan đến nét viết tay mờ cần xác nhận"
    )


class AkuDecompositionResult(BaseModel):
    """Kết quả Pha 2: toàn bộ danh sách AKU của bài học."""

    module_tag: str
    total_akus: int
    akus: list[AtomicKnowledgeUnit]


class ClozeCardKiet(BaseModel):
    """Schema cứng gồm đúng 10 trường của Note Type `Cloze card - KIET`."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    id: str = Field(..., min_length=1)
    cau_hoi: str = Field(..., alias="Cau hoi", min_length=1)
    dap_an: str = Field(..., alias="Dap an", min_length=1)
    clinical_note: str = Field(default="", alias="Clinical_Note")
    image: str = Field(default="", alias="Image")
    source: str = Field(..., alias="Source", min_length=1)
    giai_thich: str = Field(default="", alias="Giai thich")
    co_che: str = Field(default="", alias="Co che")
    note: str = Field(default="", alias="note")
    my_note: str = Field(default="", alias="my note")

    @field_validator("cau_hoi")
    @classmethod
    def validate_cloze_syntax(cls, value: str) -> str:
        if not CLOZE_SYNTAX_RE.search(value):
            raise ValueError(
                "Trường 'Cau hoi' phải chứa ít nhất một cú pháp Cloze Anki hợp lệ dạng {{c1::...}}."
            )
        if value.count("{{") != value.count("}}"):
            raise ValueError("Cú pháp dấu ngoặc nhọn {{ }} của Cloze không cân bằng.")
        return value

    @field_validator("my_note")
    @classmethod
    def validate_my_note_empty(cls, value: str) -> str:
        if value != "":
            raise ValueError("Trường 'my note' bắt buộc phải để trống hoàn toàn.")
        return value

    def to_ordered_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "Cau hoi": self.cau_hoi,
            "Dap an": self.dap_an,
            "Clinical_Note": self.clinical_note,
            "Image": self.image,
            "Source": self.source,
            "Giai thich": self.giai_thich,
            "Co che": self.co_che,
            "note": self.note,
            "my note": self.my_note,
        }


class McqCardKiet(BaseModel):
    """Schema cứng gồm đúng 12 trường của Note Type `MCQ - KIET`."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True)

    id: str = Field(..., min_length=1)
    question: str = Field(..., alias="Question", min_length=1)
    A: str = Field(..., min_length=1)
    B: str = Field(..., min_length=1)
    C: str = Field(..., min_length=1)
    D: str = Field(..., min_length=1)
    E: str = Field(default="")
    correct_answer: Literal["A", "B", "C", "D", "E"] = Field(
        ..., alias="Correct_answer"
    )
    explanation: str = Field(..., min_length=1)
    image: str = Field(default="")
    source: str = Field(..., min_length=1)
    my_note: str = Field(default="", alias="my note")

    @field_validator("A", "B", "C", "D", "E")
    @classmethod
    def validate_no_option_prefix(cls, value: str) -> str:
        if value and OPTION_PREFIX_RE.match(value):
            raise ValueError(
                f"Phương án MCQ chỉ điền nội dung, KHÔNG được chứa tiền tố như 'A. ', 'B) ': nhận được '{value[:20]}'."
            )
        return value

    @field_validator("my_note")
    @classmethod
    def validate_my_note_empty(cls, value: str) -> str:
        if value != "":
            raise ValueError("Trường 'my note' bắt buộc phải để trống hoàn toàn.")
        return value

    @model_validator(mode="after")
    def validate_correct_option_present(self) -> "McqCardKiet":
        option_map = {"A": self.A, "B": self.B, "C": self.C, "D": self.D, "E": self.E}
        if not option_map[self.correct_answer].strip():
            raise ValueError(
                f"Đáp án đúng là '{self.correct_answer}' nhưng nội dung phương án {self.correct_answer} đang trống."
            )
        return self

    def to_ordered_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "Question": self.question,
            "A": self.A,
            "B": self.B,
            "C": self.C,
            "D": self.D,
            "E": self.E,
            "Correct_answer": self.correct_answer,
            "explanation": self.explanation,
            "image": self.image,
            "source": self.source,
            "my note": self.my_note,
        }


class ClozeBatchResult(BaseModel):
    cards: list[ClozeCardKiet]
    covered_aku_ids: list[str] = Field(default_factory=list)


class McqBatchResult(BaseModel):
    cards: list[McqCardKiet]
    covered_aku_ids: list[str] = Field(default_factory=list)
