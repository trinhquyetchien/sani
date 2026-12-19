# Sani

Sani là ứng dụng dịch nhanh cho **GNOME trên Linux**. Gọi cửa sổ bằng `Ctrl+Alt+Space`, nhập văn bản và xem đồng thời bản dịch sang tiếng Nhật, Anh, Trung giản thể và Việt ngay bên dưới. Giao diện lấy cảm hứng từ cách trình bày gọn của Look; Sani chạy độc lập và giữ nguyên phím `Alt+Space` của Look.

## Ảnh chụp màn hình

![](assets/20261219-124242.png)

<!-- Thay tệp assets/screenshot.png bằng ảnh chụp màn hình của bạn -->

## Tính năng

- Tự nhận diện ngôn ngữ đầu vào và dịch sang bốn ngôn ngữ.
- Hiển thị cách đọc hiragana phía trên các từ chứa chữ Hán trong bản dịch tiếng Nhật.
- Hiển thị Pinyin có dấu thanh ngay dưới bản dịch tiếng Trung.
- Tự dịch sau khi ngừng gõ 650 ms; các yêu cầu cũ sẽ không ghi đè kết quả của văn bản mới.
- Ô nhập tự xuống dòng khi văn bản dài; `Enter` tạo dòng mới. Sao chép từng bản dịch bằng nút bên cạnh tên ngôn ngữ.
- Dùng một tiến trình duy nhất: nhấn phím tắt lần nữa để ẩn hoặc hiện lại cửa sổ.
- Tự khởi động ẩn khi đăng nhập GNOME, sẵn sàng dùng phím tắt.
- Cài ứng dụng trong tài khoản người dùng; chỉ cần quyền quản trị nếu máy còn thiếu gói hệ thống.

## Yêu cầu

- GNOME trên Linux, có hỗ trợ phím tắt tùy chỉnh của GNOME.
- Python 3, `venv`, PyGObject với GTK 4 và `xdotool` để đặt cửa sổ ở phía trên màn hình (`python3-venv`, `python3-gi`, `gir1.2-gtk-4.0`, `xdotool` trên Ubuntu/Debian).
- Kết nối Internet để dịch.

## Cài đặt

```bash
git clone https://github.com/trinhquyetchien/sani.git
cd sani
./install.sh
```

`install.sh` kiểm tra các gói hệ thống và chạy trình cài đặt Python. Nếu thiếu gói, script in lệnh cài tương ứng cho Ubuntu/Debian. Trình cài đặt tạo `.venv` trong thư mục dự án, cài Janome và pypinyin từ `requirements.txt`, tạo lối chạy `~/.local/bin/quick-translate`, tạo mục ứng dụng **Sani**, thêm `Ctrl+Alt+Space` vào danh sách phím tắt GNOME và tạo mục tự khởi động trong `~/.config/autostart/`. Sani chạy ẩn sau khi đăng nhập; nhấn phím tắt để mở ô nhập. Có thể chạy lại trình cài đặt sau khi cập nhật mã nguồn. Nó từ chối ghi đè lối chạy, mục ứng dụng hoặc mục tự khởi động đã bị thay bằng nội dung khác.

Trên máy đã cài Sani, cập nhật bằng `git pull`, chạy lại `./install.sh`, rồi thoát Sani bằng `Ctrl+Q` và mở lại. Nếu mã mới chỉ nằm trên máy khác, cần push lên GitHub trước khi laptop có thể pull về.

Chạy trực tiếp khi cần kiểm tra:

```bash
.venv/bin/python quick_translate.py
```

## Sử dụng

| Phím hoặc thao tác | Kết quả |
| --- | --- |
| `Ctrl+Alt+Space` | Mở hoặc ẩn Sani |
| Nhập văn bản | Dịch sang Nhật, Anh, Trung giản thể và Việt |
| `Enter` | Xuống dòng trong ô nhập |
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
| `install.py` | Cài lối chạy, phím tắt và mục tự khởi động cho tài khoản GNOME hiện tại |
| `install.sh` | Kiểm tra gói hệ thống và chạy trình cài đặt |
| `requirements.txt` | Thư viện dùng để tạo furigana |
| `tests/` | Kiểm tra phản hồi dịch và cách đọc tiếng Nhật |

Chạy kiểm tra:

```bash
.venv/bin/python -m unittest discover -s tests
```

## Gỡ cài đặt

Thoát Sani bằng `Ctrl+Q`, rồi xóa mục phím tắt **Sani** trong **Settings → Keyboard → Keyboard Shortcuts → Custom Shortcuts**. Xóa `~/.config/autostart/com.trinhquyetchien.QuickTranslate.desktop`, lối chạy `~/.local/bin/quick-translate` và mục ứng dụng `~/.local/share/applications/com.trinhquyetchien.QuickTranslate.desktop` nếu không còn dùng. Các bước này không ảnh hưởng tới Look.
