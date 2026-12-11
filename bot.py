
import os
import re
import asyncio
import tempfile
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN")

WELCOME = """
أهلًا بك في بوت إزالة الموسيقى 🎧

أرسل فيديو من الاستديو أو رابطًا من:

• YouTube
• Instagram
• TikTok
• Snapchat

سأحاول إزالة الموسيقى مع الحفاظ على الكلام
والأصوات الطبيعية.

لن أرسل الفيديو إذا فشلت المعالجة 🤍
"""

ALLOWED_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "tiktok.com",
    "vm.tiktok.com",
    "vt.tiktok.com",
    "snapchat.com",
    "snap.com",
)


def run_command(command):
    return subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
        timeout=3600,
    )


def valid_link(url):
    try:
        host = (urlparse(url).hostname or "").lower()
        return any(
            host == domain or host.endswith("." + domain)
            for domain in ALLOWED_DOMAINS
        )
    except Exception:
        return False


def process_video(video_path, folder):
    folder = Path(folder)
    audio_path = folder / "audio.wav"
    output_folder = folder / "separated"

    run_command([
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vn",
        "-ac", "2",
        "-ar", "44100",
        str(audio_path),
    ])

    run_command([
        "python", "-m", "demucs",
        "--two-stems=vocals",
        "-n", "htdemucs",
        "-o", str(output_folder),
        str(audio_path),
    ])

    vocals = (
        output_folder / "htdemucs" / "audio" / "vocals.wav"
    )

    if not vocals.exists() or vocals.stat().st_size == 0:
        raise RuntimeError("Separation failed")

    result = folder / "clean_video.mp4"

    run_command([
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(vocals),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        str(result),
    ])

    if not result.exists() or result.stat().st_size == 0:
        raise RuntimeError("Video creation failed")

    return result


async def send_processed(message, video_path, folder):
    result = await asyncio.to_thread(
        process_video, video_path, folder
    )

    with open(result, "rb") as video:
        await message.reply_video(
            video=video,
            caption="تمت معالجة الفيديو 🤍",
            supports_streaming=True,
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(WELCOME)


async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    await message.reply_text(
        "وصل الفيديو 🤍 جاري إزالة الموسيقى..."
    )

    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            video_path = folder / "input.mp4"

            file = await message.video.get_file()
            await file.download_to_drive(video_path)

            await send_processed(message, video_path, folder)

    except Exception as error:
        print("Video error:", error)
        await message.reply_text(
            "تعذرت المعالجة. لم أرسل الفيديو."
        )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message

    if not message.document.mime_type or not message.document.mime_type.startswith("video/"):
        return

    await message.reply_text("وصل الفيديو 🤍 جاري المعالجة...")

    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            video_path = folder / "input_video"

            file = await message.document.get_file()
            await file.download_to_drive(video_path)

            await send_processed(message, video_path, folder)

    except Exception as error:
        print("Document error:", error)
        await message.reply_text(
            "تعذرت المعالجة. لم أرسل الفيديو."
        )


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()

    if not valid_link(url):
        await update.message.reply_text(
            "أرسل رابطًا من يوتيوب أو إنستغرام أو تيك توك أو سناب شات."
        )
        return

    await update.message.reply_text(
        "وصل الرابط 🤍 جاري تنزيل الفيديو ومعالجة الصوت..."
    )

    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            template = str(folder / "source.%(ext)s")

            await asyncio.to_thread(
                run_command,
                [
                    "yt-dlp",
                    "--no-playlist",
                    "--merge-output-format", "mp4",
                    "-o", template,
                    url,
                ],
            )

            files = [
                p for p in folder.iterdir()
                if p.name.startswith("source.")
                and p.suffix.lower() in (
                    ".mp4", ".mkv", ".webm", ".mov"
                )
            ]

            if not files:
                raise RuntimeError("Download failed")

            await send_processed(
                update.message, files[0], folder
            )

    except Exception as error:
        print("Link error:", error)
        await update.message.reply_text(
            "تعذر تنزيل الرابط أو معالجة الفيديو. لم أرسل أي ملف."
        )


def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN is missing")

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.VIDEO, handle_video))
    app.add_handler(
        MessageHandler(filters.Document.VIDEO, handle_document)
    )
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_link,
        )
    )

    print("Bot is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
