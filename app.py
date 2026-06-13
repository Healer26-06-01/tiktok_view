import streamlit as st
from playwright.sync_api import sync_playwright
import pandas as pd
import time
from datetime import datetime


def get_all_data(channel_url: str, target_count: int) -> tuple[list[dict], str]:
    all_items: list[dict] = []
    channel_name = ""

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,   # PHẢI để False — headless=True bị TikTok detect
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            # Giả lập các thuộc tính browser thật
            java_script_enabled=True,
            has_touch=False,
            is_mobile=False,
        )

        # Xóa dấu hiệu automation
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3] });
            Object.defineProperty(navigator, 'languages', { get: () => ['vi-VN', 'vi', 'en-US'] });
            window.chrome = { runtime: {} };
        """)

        page = context.new_page()

        def handle_response(response):
            nonlocal channel_name
            try:
                if "api/post/item_list" in response.url:
                    data = response.json()
                    items = data.get("itemList", [])
                    for item in items:
                        if item.get("id") not in [i.get("id") for i in all_items]:
                            all_items.append(item)
                    if not channel_name and items:
                        channel_name = items[0].get("author", {}).get("uniqueId", "")
            except Exception:
                pass

        page.on("response", handle_response)

        # Vào trang chủ trước để có cookies tự nhiên
        page.goto("https://www.tiktok.com", wait_until="networkidle", timeout=30_000)
        page.wait_for_timeout(3_000)

        # Mô phỏng di chuyển chuột tự nhiên
        page.mouse.move(300, 400)
        page.wait_for_timeout(500)
        page.mouse.move(600, 300)
        page.wait_for_timeout(500)

        # Vào trang kênh
        page.goto(channel_url, wait_until="networkidle", timeout=30_000)
        page.wait_for_timeout(5_000)

        no_change = 0
        last_count = 0

        while len(all_items) < target_count:
            # Scroll tự nhiên — từng bước nhỏ thay vì nhảy 8000px
            for _ in range(4):
                page.mouse.wheel(0, 600)
                page.wait_for_timeout(300)

            page.wait_for_timeout(2_000)

            if len(all_items) == last_count:
                no_change += 1
            else:
                no_change = 0
                last_count = len(all_items)

            if no_change >= 5:
                break

        browser.close()

    return all_items[:target_count], channel_name


def parse_item(item: dict) -> dict:
    stats     = item.get("stats", {})
    create_ts = item.get("createTime", 0)
    video_id  = item.get("id", "")
    author    = item.get("author", {}).get("uniqueId", "")

    return {
        "url":         f"https://www.tiktok.com/@{author}/video/{video_id}",
        "description": item.get("desc", ""),
        "date":        datetime.fromtimestamp(int(create_ts)) if create_ts else None,
        "views":       stats.get("playCount",    0),
        "likes":       stats.get("diggCount",    0),
        "comments":    stats.get("commentCount", 0),
        "shares":      stats.get("shareCount",   0),
    }


st.title("TikTok Analyzer ⚡")
st.caption("Anti-detection mode — ngụy trang browser thật")

channel_url = st.text_input(
    "Link kênh TikTok",
    placeholder="https://www.tiktok.com/@username",
)

video_count = st.number_input(
    "Số video cần lấy",
    min_value=1,
    max_value=300,
    value=100,
)

if st.button("Phân tích"):
    if not channel_url:
        st.error("Vui lòng nhập link kênh TikTok.")
        st.stop()

    with st.spinner("Đang tải dữ liệu (browser chạy nền)..."):
        try:
            items, channel_name = get_all_data(channel_url, int(video_count))
        except Exception as e:
            st.error(f"Lỗi: {e}")
            st.stop()

    if not items:
        st.warning("Vẫn không lấy được video — TikTok có thể đang chặn IP. Thử dùng VPN hoặc đổi mạng.")
        st.stop()

    st.success(f"✅ Lấy được {len(items)} video" + (f" từ @{channel_name}" if channel_name else ""))

    results = [parse_item(item) for item in items]
    df = pd.DataFrame(results)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Tổng View",    f"{df['views'].sum():,}")
    col2.metric("Tổng Like",    f"{df['likes'].sum():,}")
    col3.metric("Tổng Comment", f"{df['comments'].sum():,}")
    col4.metric("Tổng Share",   f"{df['shares'].sum():,}")

    st.dataframe(df, use_container_width=True)

    excel_file = "tiktok_report.xlsx"
    df.to_excel(excel_file, index=False)
    with open(excel_file, "rb") as f:
        st.download_button(
            "📥 Tải Excel",
            f,
            file_name=f"tiktok_{channel_name or 'report'}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )