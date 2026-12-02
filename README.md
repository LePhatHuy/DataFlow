# DataFlow

**Hệ thống web tự động làm sạch, tổng hợp và trực quan hóa dữ liệu từ tệp Excel sử dụng Python.**

## 1. Giới thiệu

DataFlow là hệ thống web hỗ trợ người dùng tự động phân tích, làm sạch, tổng hợp và trực quan hóa dữ liệu từ các tệp Excel và CSV.

Hệ thống được xây dựng nhằm giảm thời gian xử lý dữ liệu thủ công, hạn chế sai sót và giúp người dùng dễ dàng kiểm tra chất lượng dữ liệu trước khi sử dụng.

## 2. Chức năng chính

- **Tải lên và xem trước dữ liệu:** Hỗ trợ các định dạng Excel (`.xlsx`, `.xls`) và CSV (`.csv`).
- **Phân tích dữ liệu:** Phát hiện giá trị bị thiếu, dòng trùng lặp và các lỗi định dạng theo quy tắc của hệ thống.
- **Làm sạch dữ liệu:** Hỗ trợ xử lý dữ liệu thiếu, dữ liệu không hợp lệ và loại bỏ dòng trùng lặp.
- **Tổng hợp dữ liệu:** Thống kê dữ liệu theo nhóm với các phép tính như đếm số lượng, tính tổng và tính trung bình.
- **Xuất báo cáo:** Tạo tệp Excel chứa kết quả phân tích, bảng tổng hợp và biểu đồ thống kê.
- **Quản lý tài khoản:** Đăng nhập, quản lý phiên làm việc và phân tách dữ liệu giữa các tài khoản.

## 3. Công nghệ sử dụng

| Thành phần | Công nghệ |
|---|---|
| Frontend | HTML, CSS, JavaScript |
| Backend | Python, FastAPI |
| Xử lý dữ liệu | Pandas |
| Xử lý Excel | OpenPyXL, xlrd |
| Cơ sở dữ liệu | SQLite |
| Template | Jinja2 |
| Đóng gói và triển khai | Docker, Docker Compose |

## 4. Hướng dẫn cài đặt và chạy

### Cách 1: Chạy bằng Docker (Khuyến nghị)

**Yêu cầu:**
- Windows 10/11.
- Docker Desktop đã được cài đặt và đang hoạt động.

**Bước 1: Tải mã nguồn**

```bash
git clone https://github.com/LePhatHuy/DataFlow.git
```

```bash
cd DataFlow
```

**Bước 2: Khởi động Docker**

Mở Docker Desktop, đợi Docker Engine sẵn sàng.

Tại thư mục dự án, chạy:

```bat
docker_up.bat
```

Script sẽ tự động tạo cấu hình `.env.docker` từ tệp mẫu dành cho môi trường kiểm thử cục bộ nếu chưa có, sau đó build và khởi động ứng dụng.

**Bước 3: Kiểm tra hệ thống**

```bash
docker compose ps
```

Đợi container có trạng thái `healthy`.

**Bước 4: Truy cập ứng dụng**

Mở trình duyệt và truy cập:

```text
http://127.0.0.1:8000
```

**Bước 5: Tạo tài khoản đăng nhập**

DataFlow không bật chức năng tự đăng ký công khai. Để tạo tài khoản người dùng, mở CMD tại thư mục dự án và chạy:

```bash
docker compose exec web python -m app.create_user
```

Để tạo tài khoản quản trị:

```bash
docker compose exec web python -m app.create_user --admin
```

Làm theo hướng dẫn để nhập tên đăng nhập và mật khẩu.

**Bước 6: Dừng ứng dụng**

```bat
docker_down.bat
```

Lệnh này dừng các container nhưng vẫn giữ dữ liệu trong Docker Volume.

Lưu ý: Không sử dụng `docker compose down -v` nếu chưa sao lưu dữ liệu.

### Cách 2: Chạy trực tiếp bằng Python

**Yêu cầu:**
- Python 3.14.
- Windows 10/11.

**Bước 1: Tạo môi trường ảo và cài đặt thư viện**

Tại thư mục dự án, chạy:

```bat
setup.bat
```

Script sẽ tự động tạo môi trường ảo `.venv` và cài đặt các thư viện trong `requirements.txt`.

**Bước 2: Cấu hình môi trường**

Tạo tệp `.env` từ tệp mẫu:

```bat
copy .env.example .env
```

Mở `.env` và thay giá trị `DATAFLOW_SECRET_KEY` bằng một khóa ngẫu nhiên có ít nhất 32 ký tự.

Giữ `DATAFLOW_ENV=development` và `DATAFLOW_COOKIE_SECURE=false` khi chạy cục bộ bằng HTTP.

**Bước 3: Tạo tài khoản**

Chạy:

```bat
.venv\Scripts\python.exe -m app.create_user
```

**Bước 4: Khởi động ứng dụng**

```bat
run.bat
```

**Bước 5: Truy cập hệ thống**

Mở trình duyệt:

```text
http://127.0.0.1:8000
```

Đăng nhập bằng tài khoản đã tạo để sử dụng DataFlow.

## 5. Dữ liệu mẫu

Thư mục `sample_data/` chứa các tệp CSV mẫu phục vụ thử nghiệm chức năng phân tích và làm sạch dữ liệu.

Người dùng có thể tải các tệp mẫu lên hệ thống để kiểm tra kết quả xử lý.

## 6. Thông tin dự án

**Tên dự án:** DataFlow

**Đề tài:** Xây dựng hệ thống web tự động làm sạch, tổng hợp và trực quan hóa dữ liệu từ tệp Excel sử dụng Python.

**Repository:** https://github.com/LePhatHuy/DataFlow