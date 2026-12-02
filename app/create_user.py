"""Create DataFlow accounts locally. Public self-registration is intentionally disabled."""

import argparse
import getpass

from app.auth import hash_password, validate_username, validate_password
from app.database import init_db, create_user_record


def main() -> int:
    parser = argparse.ArgumentParser(description="Tạo tài khoản DataFlow")
    parser.add_argument("--admin", action="store_true", help="Tạo tài khoản quản trị")
    args = parser.parse_args()

    init_db()
    print("=== TẠO TÀI KHOẢN DATAFLOW ===")
    try:
        username = validate_username(input("Tên đăng nhập (3-32 ký tự): "))
        password = getpass.getpass("Mật khẩu (ít nhất 12 ký tự): ")
        validate_password(password)
        confirmation = getpass.getpass("Nhập lại mật khẩu: ")
        if password != confirmation:
            print("Mật khẩu xác nhận không khớp.")
            return 1
        user_id = create_user_record(username, hash_password(password), is_admin=args.admin)
    except ValueError as exc:
        print(f"Không thể tạo tài khoản: {exc}")
        return 1
    except Exception as exc:
        message = str(exc)
        if "UNIQUE constraint failed" in message:
            print("Tên đăng nhập đã tồn tại.")
        else:
            print(f"Không thể tạo tài khoản: {message}")
        return 1

    role = "quản trị" if args.admin else "người dùng"
    print(f"Đã tạo tài khoản {role} '{username}' (ID: {user_id}).")
    print("Không chia sẻ mật khẩu với người khác.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
