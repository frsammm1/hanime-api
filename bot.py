import os
import re
import math
import time
import asyncio
import aiohttp
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton, Message
from vars import Vars
import subprocess

bot = Client(
    "HanimeBot",
    api_id=Vars.API_ID,
    api_hash=Vars.API_HASH,
    bot_token=Vars.BOT_TOKEN,
)

async def progress_bar(current, total, message, start_time, action="Downloading"):
    now = time.time()
    diff = now - start_time
    if diff < 1:
        return

    percentage = current * 100 / total
    speed = current / diff
    elapsed_time = round(diff) * 1000
    time_to_completion = round((total - current) / speed) * 1000
    estimated_total_time = elapsed_time + time_to_completion

    progress = "[{0}{1}] \n**Progress**: {2}%\n".format(
        ''.join(["█" for i in range(math.floor(percentage / 5))]),
        ''.join(["░" for i in range(20 - math.floor(percentage / 5))]),
        round(percentage, 2))

    tmp = progress + "**Speed**: {0}/s\n**Size**: {1}/{2}\n**ETA**: {3}s\n".format(
        humanbytes(speed),
        humanbytes(current),
        humanbytes(total),
        time_to_completion / 1000)

    try:
        await message.edit_text(f"{action}...\n" + tmp)
    except:
        pass

def humanbytes(size):
    if not size:
        return ""
    power = 2**10
    n = 0
    Dic_powerN = {0: ' ', 1: 'K', 2: 'M', 3: 'G', 4: 'T'}
    while size > power:
        size /= power
        n += 1
    return str(round(size, 2)) + " " + Dic_powerN[n] + 'B'


async def fetch_video_details(slug):
    url = f"http://127.0.0.1:3000/watch/{slug}"
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("results", [])[0]
                else:
                    return None
        except Exception as e:
            print(e)
            return None

def extract_slug(text):
    match = re.search(r'hanime\.tv/videos/hentai/([^/?\s]+)', text)
    if match:
        return match.group(1)
    # If not a URL, assume it's just the slug
    if " " not in text.strip() and "-" in text.strip():
        return text.strip()
    return None

async def get_video_duration(file_path):
    cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', file_path]
    process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    stdout, stderr = await process.communicate()
    try:
        duration = float(stdout.decode().strip())
        return int(duration)
    except:
        return 0

async def get_video_thumbnail(file_path, output_path):
    cmd = ['ffmpeg', '-y', '-i', file_path, '-ss', '00:00:05.000', '-vframes', '1', output_path]
    process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    await process.communicate()
    if os.path.exists(output_path):
        return output_path
    return None

async def split_video(file_path, max_size=1.95 * 1024 * 1024 * 1024):
    file_size = os.path.getsize(file_path)
    if file_size <= max_size:
        return [file_path]

    parts = math.ceil(file_size / max_size)
    duration = await get_video_duration(file_path)
    segment_time = int(duration / parts)

    base_name = os.path.splitext(file_path)[0]
    output_pattern = f"{base_name}_part%03d.mp4"

    cmd = [
        'ffmpeg', '-i', file_path,
        '-c', 'copy',
        '-map', '0',
        '-segment_time', str(segment_time),
        '-f', 'segment',
        '-reset_timestamps', '1',
        output_pattern
    ]
    process = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    await process.communicate()

    part_files = []
    i = 0
    while True:
        part_name = f"{base_name}_part{i:03d}.mp4"
        if os.path.exists(part_name):
            part_files.append(part_name)
            i += 1
        else:
            break

    return part_files

@bot.on_message(filters.command("start"))
async def start_cmd(client, message):
    text = f"Hello {message.from_user.mention}!\n\nI am an Advanced Hanime Video Downloader Bot.\nSend me a Hanime link or slug to download the video."
    reply_markup = InlineKeyboardMarkup(
        [[InlineKeyboardButton("Help", callback_data="help")]]
    )
    await message.reply_text(text, reply_markup=reply_markup)

@bot.on_message(filters.command("help") | filters.regex(r"^/help$"))
async def help_cmd(client, message):
    text = "Send me any Hanime video link or slug.\nExample:\n`https://hanime.tv/videos/hentai/overflow-1`\nor just `overflow-1`"
    await message.reply_text(text)

@bot.on_callback_query(filters.regex("help"))
async def help_cb(client, callback_query):
    text = "Send me any Hanime video link or slug.\nExample:\n`https://hanime.tv/videos/hentai/overflow-1`\nor just `overflow-1`"
    await callback_query.message.edit_text(text)

@bot.on_message(filters.text & ~filters.command(["start", "help"]))
async def handle_text(client, message):
    text = message.text
    slug = extract_slug(text)

    if not slug:
        await message.reply_text("Could not extract a valid Hanime slug from your message.")
        return

    m = await message.reply_text(f"Fetching details for `{slug}`...")
    details = await fetch_video_details(slug)

    if not details:
        await m.edit_text("Could not fetch video details. Ensure the slug is correct or the site might be temporarily down.")
        return

    buttons = []
    for stream in details.get('streams', []):
        height = stream.get('height')
        url = stream.get('url')
        size = stream.get('size_mbs')
        if url:
            buttons.append([InlineKeyboardButton(f"{height}p ({size} MB)", callback_data=f"dl_{slug}_{height}")])

    if not buttons:
        await m.edit_text("No streams found for this video.")
        return

    caption = f"**{details.get('name')}**\n\nViews: {details.get('views')}\n\nSelect a resolution to download:"
    reply_markup = InlineKeyboardMarkup(buttons)
    await m.edit_text(caption, reply_markup=reply_markup)

@bot.on_callback_query(filters.regex(r"^dl_(.*)_(.*)$"))
async def download_callback(client, callback_query):
    data = callback_query.data.split("_")
    slug = data[1]
    res = data[2]

    m = callback_query.message
    await m.edit_text(f"Fetching details for `{slug}` again...")
    details = await fetch_video_details(slug)
    if not details:
        await m.edit_text("Failed to get details.")
        return

    stream_url = None
    for stream in details.get('streams', []):
        if str(stream.get('height')) == res:
            stream_url = stream.get('url')
            break

    if not stream_url:
        await m.edit_text("Stream URL not found.")
        return

    await m.edit_text("Downloading video, please wait...")
    filename = f"{slug}_{res}p.mp4"

    try:
        # We download using ffmpeg to ensure valid m3u8 download
        cmd = [
            'ffmpeg', '-y', '-i', stream_url,
            '-c', 'copy', '-bsf:a', 'aac_adtstoasc', filename
        ]

        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )

        # basic poor man's progress for ffmpeg
        while process.returncode is None:
            await asyncio.sleep(5)
            if process.returncode is not None:
                break

        await process.communicate()

        if not os.path.exists(filename):
            await m.edit_text("Download failed.")
            return

        await m.edit_text("Download complete. Checking file size and splitting if needed...")

        part_files = await split_video(filename)
        total_parts = len(part_files)

        me = await client.get_me()
        bot_username = me.username

        for i, part_file in enumerate(part_files):
            part_msg = ""
            if total_parts > 1:
                part_msg = f" (Part {i+1}/{total_parts})"

            caption = f"**{details.get('name')}** {res}p{part_msg}\n\nExtracted by @{bot_username}"

            thumb_path = f"{part_file}_thumb.jpg"
            await get_video_thumbnail(part_file, thumb_path)
            duration = await get_video_duration(part_file)

            await m.edit_text(f"Uploading file{part_msg}...")
            start_time = time.time()

            async def prog(current, total):
                await progress_bar(current, total, m, start_time, action=f"Uploading{part_msg}")

            await client.send_video(
                chat_id=callback_query.message.chat.id,
                video=part_file,
                caption=caption,
                duration=duration,
                thumb=thumb_path if os.path.exists(thumb_path) else None,
                supports_streaming=True,
                progress=prog
            )

            # Cleanup
            if os.path.exists(part_file):
                os.remove(part_file)
            if os.path.exists(thumb_path):
                os.remove(thumb_path)

        if os.path.exists(filename) and len(part_files) > 1:
            os.remove(filename) # clean the large original file

        await m.delete()

    except Exception as e:
        await m.edit_text(f"An error occurred: {e}")
        print(e)
        if os.path.exists(filename):
            os.remove(filename)

if __name__ == "__main__":
    bot.run()
