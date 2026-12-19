# Sani

Sani là ứng dụng dịch nhanh cho **GNOME trên Linux**. Gọi cửa sổ bằng `Ctrl+Alt+Space`, nhập văn bản và xem đồng thời bản dịch sang tiếng Nhật, Anh, Trung giản thể, Hàn và Việt ngay bên dưới. Giao diện lấy cảm hứng từ cách trình bày gọn của Look; Sani chạy độc lập và giữ nguyên phím `Alt+Space` của Look.

## Ảnh chụp màn hình

![](assets/20261219-124242.png)

<!-- Thay tệp assets/screenshot.png bằng ảnh chụp màn hình của bạn -->

## Tính năng

- Tự nhận diện ngôn ngữ đầu vào và dịch sang năm ngôn ngữ.
- Chọn Ollama chạy cục bộ hoặc Google Translate; Gemini có thể làm dịch vụ dự phòng khi Google bị giới hạn.
- Hiển thị cách đọc hiragana phía trên các từ chứa chữ Hán trong bản dịch tiếng Nhật.
- Hiển thị Pinyin có dấu thanh ngay dưới bản dịch tiếng Trung.
- Nhấn `Enter` mới gửi yêu cầu dịch (tránh bị giới hạn lượt truy cập khi đang gõ); các yêu cầu cũ sẽ không ghi đè kết quả của văn bản mới.
- Ô nhập tự xuống dòng khi văn bản dài; `Shift+Enter` tạo dòng mới. Sao chép từng bản dịch bằng nút bên cạnh tên ngôn ngữ.
- Dùng một tiến trình duy nhất: nhấn phím tắt lần nữa để ẩn hoặc hiện lại cửa sổ.
- Tự khởi động ẩn khi đăng nhập GNOME, sẵn sàng dùng phím tắt.
- Cài ứng dụng trong tài khoản người dùng; chỉ cần quyền quản trị nếu máy còn thiếu gói hệ thống.

## Yêu cầu

- GNOME trên Linux, có hỗ trợ phím tắt tùy chỉnh của GNOME.
- Python 3, `venv`, PyGObject với GTK 4 và `xdotool` để đặt cửa sổ ở phía trên màn hình (`python3-venv`, `python3-gi`, `gir1.2-gtk-4.0`, `xdotool` trên Ubuntu/Debian).
- Ollama đã cài và có model nếu dùng dịch cục bộ; hoặc kết nối Internet nếu dùng Google Translate/Gemini.

## Cài đặt

### Bản phát hành Linux

Tải `sani-linux.tar.gz` từ [GitHub Releases](https://github.com/trinhquyetchien/sani/releases/latest), giải nén rồi chạy:

```bash
tar -xzf sani-linux.tar.gz
cd sani-linux
./install.sh
```

Đây là gói mã nguồn kèm trình cài đặt, không phải binary độc lập. Trình cài đặt sẽ báo và hướng dẫn cài các gói hệ thống còn thiếu. Ollama và model dịch cần được cài riêng nếu chọn provider Ollama.

### Cài từ mã nguồn

```bash
git clone https://github.com/trinhquyetchien/sani.git
cd sani
./install.sh
```

`install.sh` kiểm tra các gói hệ thống và chạy trình cài đặt Python. Nếu thiếu gói, script in lệnh cài tương ứng cho Ubuntu/Debian. Trình cài đặt tạo `.venv` trong thư mục dự án, cài Janome và pypinyin từ `requirements.txt`, tạo lối chạy `~/.local/bin/quick-translate`, tạo mục ứng dụng **Sani**, thêm `Ctrl+Alt+Space` vào danh sách phím tắt GNOME và tạo mục tự khởi động trong `~/.config/autostart/`. Sani chạy ẩn sau khi đăng nhập; nhấn phím tắt để mở ô nhập. Có thể chạy lại trình cài đặt sau khi cập nhật mã nguồn. Nó từ chối ghi đè lối chạy, mục ứng dụng hoặc mục tự khởi động đã bị thay bằng nội dung khác.

Trên máy đã cài Sani, cập nhật bằng `git pull`, chạy lại `./install.sh`, rồi thoát Sani bằng `Ctrl+Q` và mở lại. Nếu mã mới chỉ nằm trên máy khác, cần push lên GitHub trước khi laptop có thể pull về.

GitHub Actions chạy tests khi push lên `main` hoặc mở pull request. Push tag có dạng `v*` sẽ chạy kiểm tra và tạo GitHub Release kèm gói Linux.

Chạy trực tiếp khi cần kiểm tra:

```bash
.venv/bin/python quick_translate.py
```

## Sử dụng

| Phím hoặc thao tác | Kết quả |
| --- | --- |
| `Ctrl+Alt+Space` | Mở hoặc ẩn Sani |
| Nhập văn bản | Dịch sang Nhật, Anh, Trung giản thể, Hàn và Việt |
| `Enter` | Dịch văn bản hiện tại |
| `Shift+Enter` | Xuống dòng trong ô nhập |
| Nút sao chép trên từng dòng | Sao chép bản dịch đó |
| `Ctrl+,` | Mở cài đặt nguồn dịch, URL/model Ollama và Gemini API |
| `Esc` | Ẩn cửa sổ |
| `Ctrl+Q` | Thoát hẳn ứng dụng |

## Cài đặt nguồn dịch

Nhấn `Ctrl+,` để mở **Cài đặt Sani**, chọn **Nguồn dịch**, cấu hình các trường cần thiết rồi nhấn **Lưu**. Lựa chọn được lưu tại `~/.config/sani/config.json`; API key được lưu với quyền chỉ chủ tài khoản đọc (`600`).

- **Ollama (local)** là lựa chọn mặc định. Sani gửi văn bản tới Ollama tại URL đã cấu hình (mặc định `http://127.0.0.1:11434`) và dùng model đã chọn trong dropdown **Ollama model** (mặc định `gemma3:latest`). Nhấn **Scan models** để liệt kê model cục bộ đã tải và chọn một model; nếu chưa có model, Sani gợi ý lệnh `ollama pull <model>`. Cần cài và chạy Ollama riêng. API key Gemini không được dùng khi provider này đang chọn. Sau khi model có sẵn, dịch qua Ollama mặc định không cần Internet.
- **Google Translate** gửi yêu cầu tới dịch vụ Google không chính thức, không cần API key nhưng có thể bị giới hạn lượt. Khi gặp HTTP 429, nếu đã nhập **Gemini API key**, Sani sẽ tự gửi một yêu cầu Gemini để dịch các ngôn ngữ bị giới hạn. Ô **Model Gemini** mặc định là `gemini-3.5-flash-lite`.

Khi bắt đầu dịch, trạng thái trên các hàng cho biết provider đang dùng, ví dụ **“Đang dịch bằng Ollama (gemma3:latest)…”** hoặc **“Đang dịch bằng Google Translate…”**. Nếu Google bị giới hạn và chuyển sang dự phòng, trạng thái sẽ báo Gemini. Thay đổi provider sẽ vô hiệu hóa kết quả của yêu cầu đang chạy; nhấn `Enter` để gửi yêu cầu mới với lựa chọn vừa lưu.

## Cách hoạt động và quyền riêng tư

Văn bản được gửi tới provider đang chọn khi bạn nhấn `Enter`. Với Ollama, văn bản được gửi tới máy chủ Ollama ở URL cấu hình; mặc định là máy cục bộ. Với Google Translate, Sani gửi năm yêu cầu riêng tới endpoint không chính thức `translate.googleapis.com/translate_a/single` (`client=gtx`) song song. Endpoint này không cần khóa API nhưng có thể giới hạn lượt truy cập hoặc thay đổi mà không báo trước. Nếu Google trả HTTP `429` và bạn đã nhập **Gemini API key**, Sani gửi **một yêu cầu** tới Gemini API để dịch các ngôn ngữ bị giới hạn. Key có thể được đặt trong cài đặt hoặc qua biến môi trường `GEMINI_API_KEY`; khi lưu trong tệp cấu hình, key được giới hạn quyền đọc cho tài khoản hiện tại.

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
