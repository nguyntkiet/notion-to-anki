# Quy tắc Xử lý Slide Bài giảng & Ghi chú Viết tay (Slide + Handwritten Notes)

Tài liệu này quy định quy trình 5 lớp để đọc, phân tích sâu, nối kết xuyên slide và sinh câu hỏi bao quát đủ 4 bậc nhận thức (`Ghi nhớ` – `Thông hiểu` – `Vận dụng` – `Vận dụng cao`) từ **slide bài giảng y khoa (PDF/PPTX/ảnh) có kèm ghi chú viết tay, highlight, mũi tên, khoanh tròn**.

## 1. Lớp 1 – Tách lớp thị giác & văn bản (Layer Extraction)
- **Không chỉ đọc text layer:** Các tệp PDF xuất từ GoodNotes/Notability/iPad thường *flatten* toàn bộ ghi chú viết tay và highlight thành ảnh (`annots=0`), và thường có các trang sơ đồ hoặc slide phụ lục ghép cuối file không có text layer.
- Bắt buộc xử lý song song:
  1. Trích xuất `text` layer và PDF annotations từng trang (nếu có).
  2. Render từng trang slide thành ảnh PNG rõ nét để đọc toàn bộ chữ viết tay, màu mực, highlight, gạch chân, khoanh tròn, dấu sao (`*`), mũi tên nối và sơ đồ tiếng Anh/tiếng Việt.

## 2. Lớp 2 – Hợp nhất ngữ nghĩa & Phân định 4 Loại Slide Đặc biệt (Weighted Slide IR)
Mỗi slide được chuẩn hóa thành `SlideIRItem` gồm `slide_role` và 5 thành phần ngữ nghĩa (`printed_content`, `handwritten_notes` có `linked_to` + `intent`, `emphasis_signals`, `cross_slide_links`, `uncertainty_flags`):

### Quy tắc bắt buộc cho 4 loại Slide đặc biệt trong bài giảng UMP (`slide_role`)
1. **`learning_objectives` & `take_home_summary` (Slide "Mục tiêu học tập" & "Thông điệp quan trọng"):**
   - Đóng vai trò **khung đáp án chuẩn của giảng viên**. Mọi mệnh đề kết luận trên các slide này bắt buộc được gắn `salience_tier = "P0_special"` và phải có câu hỏi kiểm tra ở bậc `[Thông hiểu]` hoặc `[Vận dụng]`.
2. **`clicker_question` (Slide "Clicker" / Câu hỏi lượng giá trên lớp):**
   - Đánh dấu `is_clicker_anchor = True` và `salience_tier = "P0_special"`.
   - Bắt buộc khai thác kép: **(a)** 1 thẻ chuẩn hóa giữ nguyên trọng tâm câu Clicker gốc kèm giải thích sâu lý do chọn/loại trừ từng phương án, và **(b)** 1–2 thẻ biến thể (`Clicker Perturbation`) đảo góc hỏi hoặc xoáy sâu vào cơ chế/phương án nhiễu của câu Clicker đó.
3. **`visual_diagram_only` (Slide sơ đồ cơ chế / hình triệu chứng tiếng Anh ít hoặc không có chữ Việt):**
   - Phải trích xuất đầy đủ các nhãn triệu chứng, cấu trúc hóa học, bước chuyển hóa và bảng chú giải (`KEY`) trên hình (VD: *Exophthalmos*, *Pretibial myxedema*, *Loss of outer third of eyebrows*, *Carpal tunnel syndrome*, các bước `A–F` trên sơ đồ nang giáp...).
   - Dùng làm AKU nhận diện/so sánh trực tiếp VÀ làm kho triệu chứng hợp lệ để dựng tình huống lâm sàng (vignette) cho câu `[Vận dụng]` / `[Vận dụng cao]`.
4. **`supplemental_appendix` (Slide chi tiết/phụ lục ghép thêm cuối file) & Bản đồ Liên kết Xuyên Slide (`Global Lesson Map`):**
   - Phải đối chiếu chéo toàn bài trước khi sinh câu hỏi: nếu bảng tổng hợp đầu bài để dấu `?` hoặc viết tóm tắt (VD: Slide 17 ghi `Muối Iodide: T ½ ?`, `I-ốt phóng xạ: tương tự iodine`), phải nối với slide chi tiết hoặc slide phụ lục cuối bài (VD: Slide 48 ghi `T1/2 không rõ`, Slide 49 ghi `T1/2: 8 ngày, thải trừ hoàn toàn sau 2 tháng`) qua `cross_slide_refs`.
   - Với chữ viết tay thực sự mờ không có slide khác giải thích, giữ trong `uncertainty_flags` và **tuyệt đối không tự đoán số liệu**.

## 3. Lớp 3 – Phân rã AKU Đa bậc Nhận thức (Zero-Omission + Bloom Tagging)
Mỗi AKU trên slide được gắn đầy đủ:
- `slide_number` & `cross_slide_refs` (danh sách các trang slide phối hợp kiến thức).
- `origin`: `slide_text` | `slide_image` | `handwritten` | `combined`.
- `salience_tier`: `P0_special` (có ghi chú tay, highlight/khoanh tròn/dấu `*`, Clicker, Thông điệp quan trọng, ngoại lệ/bẫy thi) | `P1_core` | `P2_detail`.
- `bloom_level` (bậc chính) và `target_bloom_levels` (danh sách bậc cần sinh thẻ):
  - Với `P2_detail`: thường `["remember"]` hoặc `["understand"]`.
  - Với `P0_special` và `P1_core`: khuyến khích **phủ kép** (VD: `["remember", "apply"]` hoặc `["understand", "analyze"]`) để vừa thuộc chắc chi tiết nền, vừa rèn tư duy xử lý đề thi UMP.

## 4. Lớp 4 – Quy tắc Sinh câu hỏi theo 2 Trục Độc lập (Định dạng thẻ × Bậc tư duy)
- **Trục 1 – Định dạng thẻ (`mcq` | `cloze` | `both`) là lựa chọn cứng:**
  - Khi người dùng yêu cầu `mcq`, **100% thẻ ở mọi bậc** (`[Ghi nhớ]`, `[Thông hiểu]`, `[Vận dụng]`, `[Vận dụng cao]`) đều phải sinh thành `MCQ - KIET`. Không tự ý chuyển câu `[Ghi nhớ]`/`[Thông hiểu]` sang Cloze.
- **Trục 2 – Chế độ độ khó (`--difficulty`):**
  - `all` *(mặc định)*: Sinh trọn vẹn cả Lớp Nền (`[Ghi nhớ]`, `[Thông hiểu]`) lẫn Lớp Thi UMP (`[Vận dụng]`, `[Vận dụng cao]`).
  - `foundation`: Chỉ tập trung `[Ghi nhớ]` + `[Thông hiểu]` phủ sạch 100% chi tiết.
  - `clinical`: Tập trung `[Thông hiểu]` + `[Vận dụng]` + `[Vận dụng cao]`.
  - `high_order`: Chuyên sâu `[Vận dụng]` + `[Vận dụng cao]` (tình huống lâm sàng, ma trận 2×2, bẫy đối xứng, tổng hợp đa slide).

## 5. Lớp 5 – Checkpoint xác nhận & Kiểm định Toàn diện
- Xuất báo cáo Checkpoint gồm `uncertainty_flags`, danh sách `P0_special`, `Clicker Anchors` và phân bố 4 bậc Bloom.
- Kiểm định bắt buộc:
  1. **100% AKU** và **100% `handwritten_notes`** có giá trị học thuật được bao phủ.
  2. Mọi thẻ đều gắn nhãn bậc nhận thức (`[Ghi nhớ]`, `[Thông hiểu]`, `[Vận dụng]`, `[Vận dụng cao]`) để thống kê phân bố tư duy và tự động gắn tag lọc ôn tập trong `.apkg`.
  3. Chạy `ump-anki validate ... --strict` đạt `[PASS]` trước khi đóng gói.
