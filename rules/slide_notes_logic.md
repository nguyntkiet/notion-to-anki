# Quy tắc Xử lý Slide Bài giảng & Ghi chú Viết tay (Slide + Handwritten Notes)

Tài liệu này quy định quy trình 5 lớp để đọc, phân tích sâu và sinh câu hỏi bao quát từ **slide bài giảng y khoa (PDF/PPTX/ảnh) có kèm ghi chú viết tay, highlight, mũi tên, khoanh tròn**.

## 1. Lớp 1 – Tách lớp thị giác & văn bản (Layer Extraction)
- **Không chỉ đọc text layer:** Các tệp PDF xuất từ GoodNotes/Notability/iPad thường *flatten* toàn bộ ghi chú viết tay và highlight thành ảnh (`annots=0`), thậm chí một số slide là ảnh thuần không có text layer.
- Bắt buộc xử lý song song:
  1. Trích xuất `text` layer từng trang (nếu có) để giữ chính xác chữ in và số liệu.
  2. Render từng trang slide thành ảnh PNG độ phân giải đủ rõ để Vision đọc toàn bộ chữ viết tay, màu mực, highlight, gạch chân, khoanh tròn, mũi tên nối và sơ đồ.

## 2. Lớp 2 – Hợp nhất ngữ nghĩa có gắn trọng số (Weighted Slide IR)
Mỗi slide được chuẩn hóa thành cấu trúc gồm 5 thành phần:
1. `printed_content`: Nội dung chữ in, bảng biểu, nhãn sơ đồ gốc trên slide.
2. `handwritten_notes`: Toàn bộ chữ viết tay, ghi chú gõ thêm của sinh viên — **bắt buộc ghi rõ liên kết tới đối tượng nào trên slide** (`linked_to`) và mục đích (`intent`: bổ sung trọng tâm, giải nghĩa viết tắt, ngoại lệ/bẫy thi, cảnh báo tác dụng phụ, đính chính slide).
3. `emphasis_signals`: Tín hiệu nhấn mạnh thị giác (`highlight_yellow/orange/blue`, `underline_red/blue`, `circle_red`, dấu `*`, mũi tên nối ý).
4. `cross_slide_links`: Liên kết giữa ghi chú ở slide $N$ với nội dung làm rõ ở slide khác (ví dụ ghi chú mờ trên bảng tổng hợp được làm rõ ở slide chi tiết phía sau).
5. `uncertainty_flags`: Các chữ viết tay mờ, ký hiệu không chắc chắn hoặc ô trên slide bỏ ngỏ (ví dụ `T1/2 ?`). **Tuyệt đối không tự đoán hoặc tự bịa số liệu** cho các mục này.

## 3. Lớp 3 – Phân rã AKU nâng cao (Zero-Omission + Chi tiết đặc biệt)
Mở rộng thông tin phân loại AKU khi đầu vào là slide:
- `slide_number`: Số trang slide nguồn.
- `origin`: `slide_text` | `slide_image` | `handwritten` | `combined`.
- `salience_tier`:
  - `P0_special`: Chi tiết có ghi chú viết tay, được highlight/khoanh tròn/gạch chân, ngoại lệ, ngưỡng cắt, chống chỉ định hoặc bẫy thi.
  - `P1_core`: Kiến thức trọng tâm trên slide in và sơ đồ chính.
  - `P2_detail`: Chi tiết bổ trợ nhỏ nhưng cần phủ để đạt Zero-Omission.
- `detail_tags`: Gắn nhãn đặc thù như `ngoai_le`, `con_so_nguong_cat`, `bay_thi`, `co_che_nhan_qua`, `so_sanh_phan_biet`, `hinh_anh_do_thi`, `viet_tat`.

## 4. Lớp 4 – Quy tắc Sinh câu hỏi & Tách 2 trục độc lập
- **Trục 1 – Định dạng thẻ (`mcq` | `cloze` | `both`) là lựa chọn cứng của người dùng:**
  - Khi người dùng yêu cầu **`mcq`**, **100% AKU** (bao gồm cả câu hỏi mức **Nhớ** và **Thông hiểu**) bắt buộc phải được tạo dưới dạng **`MCQ - KIET`**. Không tự ý chuyển các ý Nhớ/Thông hiểu sang `Cloze card - KIET`.
  - Khi người dùng yêu cầu **`cloze`**, **100% AKU** được tạo dưới dạng **`Cloze card - KIET`**.
- **Trục 2 – Mức độ tư duy & Chi tiết đặc biệt (`P0_special`):**
  - Mức **Nhớ / Thông hiểu** trong chế độ `mcq` dùng Mô hình 9 (biến thể MCQ trực diện, ngắn gọn, 3 phương án nhiễu cùng nhóm trong bài).
  - Mức **Vận dụng / Cơ chế / Bẫy thi** dùng Mô hình 1–8.
  - Với AKU **`P0_special`**: tăng độ phủ bằng cách tạo câu hỏi đa góc độ trong **cùng định dạng đã chọn** (ví dụ ở chế độ `mcq`: 1 câu hỏi thẳng chi tiết/ngưỡng + 1 câu tình huống/phủ định bẫy).

## 5. Lớp 5 – Checkpoint xác nhận & Kiểm định độ phủ
- Xuất danh sách `uncertainty_flags` để người dùng xác nhận các nét chữ viết tay mờ trước hoặc ngay khi rà soát bộ thẻ.
- Kiểm định bắt buộc:
  1. **100% AKU** được phủ bởi ít nhất 1 thẻ đúng định dạng yêu cầu.
  2. **100% `handwritten_notes`** có giá trị học thuật phải được đưa vào câu hỏi, đáp án hoặc `Clinical_Note` / `explanation`.
  3. Chạy `ump-anki validate ... --strict` đạt `[PASS]` trước khi đóng gói.
