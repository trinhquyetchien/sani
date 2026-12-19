# Sani

Sani là ứng dụng dịch nhanh cho **GNOME trên Linux**. Gọi cửa sổ bằng `Ctrl+Alt+Space`, nhập văn bản và xem đồng thời bản dịch sang tiếng Nhật, Anh, Trung giản thể và Việt ngay bên dưới. Giao diện lấy cảm hứng từ cách trình bày gọn của Look; Sani chạy độc lập và giữ nguyên phím `Alt+Space` của Look.

## Tính năng

- Tự nhận diện ngôn ngữ đầu vào và dịch sang bốn ngôn ngữ.
- Hiển thị cách đọc hiragana phía trên các từ chứa chữ Hán trong bản dịch tiếng Nhật.
- Hiển thị Pinyin có dấu thanh ngay dưới bản dịch tiếng Trung.
- Tự dịch sau khi ngừng gõ 650 ms; các yêu cầu cũ sẽ không ghi đè kết quả của văn bản mới.
- Bấm biểu tượng gửi hoặc `Enter` để dịch ngay; sao chép từng bản dịch bằng nút bên cạnh tên ngôn ngữ.
- Dùng một tiến trình duy nhất: nhấn phím tắt lần nữa để ẩn hoặc hiện lại cửa sổ.
- Cài trong tài khoản người dùng, không cần quyền quản trị.

## Yêu cầu

- GNOME trên Linux, có hỗ trợ phím tắt tùy chỉnh của GNOME.
- Python 3, `venv` và PyGObject với GTK 4 (`python3-venv`, `python3-gi`, `gir1.2-gtk-4.0` trên Ubuntu/Debian).
- Kết nối Internet để dịch.

## Cài đặt

```bash
git clone https://github.com/trinhquyetchien/sani.git
cd sani
python3 install.py
```

Trình cài đặt tạo `.venv` trong thư mục dự án, cài Janome và pypinyin từ `requirements.txt`, tạo lối chạy `~/.local/bin/quick-translate`, tạo mục ứng dụng **Sani**, và thêm `Ctrl+Alt+Space` vào danh sách phím tắt GNOME. Có thể chạy lại trình cài đặt sau khi cập nhật mã nguồn. Nó từ chối ghi đè lối chạy hoặc mục ứng dụng đã bị thay bằng nội dung khác.

Chạy trực tiếp khi cần kiểm tra:

```bash
.venv/bin/python quick_translate.py
```

## Sử dụng

| Phím hoặc thao tác | Kết quả |
| --- | --- |
| `Ctrl+Alt+Space` | Mở hoặc ẩn Sani |
| Nhập văn bản | Dịch sang Nhật, Anh, Trung giản thể và Việt |
| Biểu tượng gửi hoặc `Enter` | Dịch ngay, không chờ hết 650 ms |
| Nút sao chép trên từng dòng | Sao chép bản dịch đó |
| `Esc` | Ẩn cửa sổ |
| `Ctrl+Q` | Thoát hẳn ứng dụng |

## Cách hoạt động và quyền riêng tư

Sani gửi văn bản bạn nhập tới endpoint không chính thức của Google Translate (`translate.googleapis.com/translate_a/single`, `client=gtx`) sau khi bạn ngừng gõ 650 ms. Mỗi ngôn ngữ là một yêu cầu mạng riêng, chạy song song để giao diện không bị đứng. Endpoint này không cần khóa API nhưng có thể giới hạn lượt truy cập hoặc thay đổi mà không báo trước. Khi mạng hoặc dịch vụ lỗi, Sani hiển thị lỗi ở dòng ngôn ngữ tương ứng.

Furigana được tạo **trên máy** bằng Janome sau khi nhận bản dịch tiếng Nhật. Pinyin được tạo **trên máy** bằng pypinyin sau khi nhận bản dịch tiếng Trung. Không có yêu cầu mạng riêng để lấy cách đọc. Cách đọc có thể sai với tên riêng hoặc từ hiếm. Nút sao chép vẫn sao chép văn bản dịch gốc, không kèm cách đọc.

Sani không lưu lịch sử bản dịch và không gửi văn bản tới máy chủ riêng của dự án. Khi mở lại cửa sổ, nội dung ô nhập vẫn còn trong tiến trình hiện tại để bạn có thể sửa và dịch tiếp.

## Cấu trúc dự án

| Tệp | Vai trò |
| --- | --- |
| `quick_translate.py` | Giao diện GTK 4, xử lý phím, gọi dịch vụ và cập nhật kết quả |
| `furigana.py` | Tách từ tiếng Nhật và chuyển cách đọc sang hiragana bằng Janome |
| `pinyin.py` | Tạo cách đọc Pinyin có dấu thanh cho tiếng Trung |
| `install.py` | Cài lối chạy và phím tắt cho tài khoản GNOME hiện tại |
| `requirements.txt` | Thư viện dùng để tạo furigana |
| `tests/` | Kiểm tra phản hồi dịch và cách đọc tiếng Nhật |

Chạy kiểm tra:

```bash
.venv/bin/python -m unittest discover -s tests
```

## Gỡ cài đặt

Thoát Sani bằng `Ctrl+Q`, rồi xóa mục phím tắt **Sani** trong **Settings → Keyboard → Keyboard Shortcuts → Custom Shortcuts**. Xóa liên kết `~/.local/bin/quick-translate` và mục ứng dụng `~/.local/share/applications/com.trinhquyetchien.QuickTranslate.desktop` nếu không còn dùng. Các bước này không ảnh hưởng tới Look.
