import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path

from playwright.async_api import async_playwright
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ===== AYARLAR =====
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "8971424842_PLACEHOLDER")
ADMIN_CHAT_ID = int(os.environ.get("ADMIN_CHAT_ID", "5271424842"))
CHECK_INTERVAL = int(os.environ.get("CHECK_INTERVAL", "300"))  # 5 dakika

DATA_FILE = Path("data.json")

# ===== LOGLAMA =====
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ===== VERİ YÖNETİMİ =====
def load_data():
    if DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"urls": {}, "last_status": {}}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ===== YETKİ KONTROLÜ =====
def is_admin(update: Update) -> bool:
    return update.effective_user.id == ADMIN_CHAT_ID

# ===== STOK KONTROLÜ (PLAYWRIGHT) =====
async def check_stock(page, url: str) -> str:
    """Sayfadaki stok durumunu kontrol eder. 'in_stock' veya 'out_of_stock' döner."""
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)

        content = await page.content()
        content_lower = content.lower()

        # Shopier için stok kontrolü
        # "Sepete Ekle" butonu varsa stokta, "Tükendi" yazıyorsa yok
        if "tükendi" in content_lower or "tukendi" in content_lower or "out of stock" in content_lower:
            return "out_of_stock"

        if "sepete ekle" in content_lower or "add to cart" in content_lower or "satın al" in content_lower:
            return "in_stock"

        # Buton kontrolü
        try:
            add_button = await page.query_selector('button:has-text("Sepete Ekle"), button:has-text("Add to Cart")')
            if add_button:
                return "in_stock"
            sold_out = await page.query_selector('button:has-text("Tükendi"), button:has-text("Sold Out")')
            if sold_out:
                return "out_of_stock"
        except:
            pass

        return "unknown"
    except Exception as e:
        logger.error(f"Stok kontrolü hatası {url}: {e}")
        return "error"

# ===== TELEGRAM KOMUTLARI =====
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    text = (
        "🤖 *Stok Takip Bot Aktif*\n\n"
        "📌 Komutlar:\n"
        "• /add <URL> - Ürün ekle\n"
        "• /remove <URL> - Ürün çıkar\n"
        "• /list - Takip listesi\n"
        "• /check - Şimdi kontrol et\n"
        "• /clear - Tüm listeyi temizle\n"
        "• /help - Yardım\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start_cmd(update, context)

async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    if not context.args:
        await update.message.reply_text("❌ Kullanım: /add <URL>")
        return

    url = context.args[0]
    if not url.startswith("http"):
        await update.message.reply_text("❌ Geçerli bir URL girin (https://...)")
        return

    data = load_data()
    if url in data["urls"]:
        await update.message.reply_text("⚠️ Bu URL zaten takipte.")
        return

    data["urls"][url] = {
        "added": datetime.now().isoformat(),
        "name": url.split("/")[-1] or "Ürün"
    }
    save_data(data)

    await update.message.reply_text(f"✅ Eklendi!\n\n🔗 {url}")

async def remove_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    if not context.args:
        await update.message.reply_text("❌ Kullanım: /remove <URL>")
        return

    url = context.args[0]
    data = load_data()

    if url in data["urls"]:
        del data["urls"][url]
        if url in data["last_status"]:
            del data["last_status"][url]
        save_data(data)
        await update.message.reply_text(f"✅ Silindi!\n\n🔗 {url}")
    else:
        await update.message.reply_text("⚠️ Bu URL takipte değil.")

async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    data = load_data()
    urls = data["urls"]
    last_status = data["last_status"]

    if not urls:
        await update.message.reply_text("📭 Takip listesi boş.\n\nURL eklemek için: /add <URL>")
        return

    lines = [f"📋 *Takip Listesi* ({len(urls)} ürün)\n"]
    for i, (url, info) in enumerate(urls.items(), 1):
        status = last_status.get(url, "bilinmiyor")
        emoji = "🟢" if status == "in_stock" else "🔴" if status == "out_of_stock" else "⚪"
        lines.append(f"{i}. {emoji} `{url}`")

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown", disable_web_page_preview=True)

async def clear_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    data = load_data()
    count = len(data["urls"])
    data["urls"] = {}
    data["last_status"] = {}
    save_data(data)
    await update.message.reply_text(f"🗑️ {count} ürün silindi. Liste temiz.")

async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Yetkiniz yok.")
        return

    await update.message.reply_text("🔄 Kontrol ediliyor...")
    await run_check(context, notify=False)

# ===== OTOMATİK KONTROL =====
async def run_check(context: ContextTypes.DEFAULT_TYPE, notify: bool = True):
    data = load_data()
    urls = list(data["urls"].keys())

    if not urls:
        return

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        context_browser = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        )
        page = await context_browser.new_page()

        for url in urls:
            try:
                current = await check_stock(page, url)
                previous = data["last_status"].get(url)

                if current != previous and current != "unknown" and current != "error":
                    emoji = "🟢" if current == "in_stock" else "🔴"
                    text = "STOKTA" if current == "in_stock" else "TÜKENDİ"

                    msg = (
                        f"{emoji} *STOK DEĞİŞTİ: {text}*\n\n"
                        f"🔗 {url}\n"
                        f"⏰ {datetime.now().strftime('%H:%M:%S')}"
                    )

                    try:
                        await context.bot.send_message(
                            chat_id=ADMIN_CHAT_ID,
                            text=msg,
                            parse_mode="Markdown",
                            disable_web_page_preview=True
                        )
                    except Exception as e:
                        logger.error(f"Telegram mesaj hatası: {e}")

                data["last_status"][url] = current
                save_data(data)
                await asyncio.sleep(2)
            except Exception as e:
                logger.error(f"URL kontrol hatası {url}: {e}")

        await browser.close()

async def periodic_check(context: ContextTypes.DEFAULT_TYPE):
    await run_check(context, notify=True)

# ===== ANA FONKSİYON =====
def main():
    logger.info("🤖 Bot başlatıldı.")

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CommandHandler("remove", remove_cmd))
    app.add_handler(CommandHandler("list", list_cmd))
    app.add_handler(CommandHandler("clear", clear_cmd))
    app.add_handler(CommandHandler("check", check_cmd))

    # Periyodik kontrol job'ı
    app.job_queue.run_repeating(periodic_check, interval=CHECK_INTERVAL, first=10)

    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()