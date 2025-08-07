import os
import time
import gspread
from dotenv import load_dotenv
from googleapiclient.discovery import build
from google.oauth2.service_account import Credentials
from gspread.exceptions import APIError

# --- 環境変数読み込み ---
load_dotenv()
API_KEY = os.getenv("YOUTUBE_API_KEY")
SPREADSHEET_ID = os.getenv("GOOGLE_SHEET_ID")
CREDENTIALS_JSON = os.getenv("SERVICE_ACCOUNT_JSON")

# --- Google認証 ---
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
credentials = Credentials.from_service_account_file(CREDENTIALS_JSON, scopes=SCOPES)
gc = gspread.authorize(credentials)

try:
    sh = gc.open_by_key(SPREADSHEET_ID)
except APIError as e:
    print("❌ スプレッドシートにアクセスできません。IDまたは共有設定を確認してください。")
    exit()

# --- YouTube API ---
youtube = build("youtube", "v3", developerKey=API_KEY)


def get_channel_id_and_title(url):
    if "channel/" in url:
        channel_id = url.split("channel/")[1].split("/")[0]
    elif "user/" in url:
        username = url.split("user/")[1].split("/")[0]
        res = youtube.channels().list(forUsername=username, part="id").execute()
        channel_id = res["items"][0]["id"] if res["items"] else None
    elif "@" in url:
        handle = url.split("/")[-1]
        res = youtube.search().list(q=handle, type="channel", part="snippet", maxResults=1).execute()
        channel_id = res["items"][0]["snippet"]["channelId"] if res["items"] else None
    else:
        return None, None

    if not channel_id:
        return None, None

    ch_data = youtube.channels().list(part="snippet", id=channel_id).execute()
    title = ch_data["items"][0]["snippet"]["title"] if ch_data["items"] else channel_id
    return channel_id, title


def get_uploads_playlist_id(channel_id):
    res = youtube.channels().list(
        part="contentDetails",
        id=channel_id
    ).execute()
    uploads_id = res["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    return uploads_id


def get_all_videos_from_uploads_playlist(uploads_playlist_id):
    videos = []
    next_page_token = None
    while True:
        res = youtube.playlistItems().list(
            part="snippet",
            playlistId=uploads_playlist_id,
            maxResults=50,
            pageToken=next_page_token
        ).execute()
        for item in res["items"]:
            video_id = item["snippet"]["resourceId"]["videoId"]
            title = item["snippet"]["title"]
            url = f"https://www.youtube.com/watch?v={video_id}"
            videos.append({"title": title, "url": url, "videoId": video_id})
        next_page_token = res.get("nextPageToken")
        if not next_page_token:
            break
        time.sleep(0.5)  # API負荷軽減
    return videos


def write_videos_to_sheet(sh, sheet_name, videos):
    if sheet_name in [ws.title for ws in sh.worksheets()]:
        ws = sh.worksheet(sheet_name)
        ws.clear()
    else:
        ws = sh.add_worksheet(title=sheet_name[:100], rows=str(len(videos)+10), cols="3")

    ws.update(range_name="A1:C1", values=[["タイトル", "URL", "動画ID"]])
    data = [[v["title"], v["url"], v["videoId"]] for v in videos]
    ws.update(range_name=f"A2:C{len(videos)+1}", values=data)


def get_all_comments(video_id):
    comments = []
    next_page_token = None
    while True:
        res = youtube.commentThreads().list(
            part="snippet",
            videoId=video_id,
            maxResults=100,
            pageToken=next_page_token,
            textFormat="plainText"
        ).execute()
        for item in res.get("items", []):
            comment = item["snippet"]["topLevelComment"]["snippet"]
            author = comment["authorDisplayName"]
            text = comment["textDisplay"]
            like = comment["likeCount"]
            comments.append([author, text, like])
        next_page_token = res.get("nextPageToken")
        if not next_page_token:
            break
        time.sleep(1)  # レート制限対策
    return comments


def write_comments_to_sheet(sh, sheet_name, comments):
    if sheet_name in [ws.title for ws in sh.worksheets()]:
        ws = sh.worksheet(sheet_name)
        ws.clear()
    else:
        ws = sh.add_worksheet(title=sheet_name[:100], rows=str(len(comments)+10), cols="3")

    ws.update(range_name="A1:C1", values=[["ユーザー名", "コメント内容", "高評価数"]])
    ws.update(range_name=f"A2:C{len(comments)+1}", values=comments)


# =================== MAIN ===================
def main():
    url = input("🔗 チャンネルURLを入力してください: ").strip()
    channel_id, channel_title = get_channel_id_and_title(url)
    if not channel_id:
        print("❌ チャンネルが見つかりませんでした。")
        return

    print(f"📺 『{channel_title}』の動画を取得中...")
    uploads_playlist_id = get_uploads_playlist_id(channel_id)
    videos = get_all_videos_from_uploads_playlist(uploads_playlist_id)
    print(f"✅ {len(videos)}件の動画を取得しました。")

    write_videos_to_sheet(sh, sheet_name=channel_title, videos=videos)
    print(f"📝 シート『{channel_title}』に動画リストを保存しました。")

    while True:
        get_c = input("💬 コメントを取得しますか？（はい/いいえ）: ").strip()
        if get_c != "はい":
            print("👍 コメント取得スキップ。処理完了。")
            break

        video_url = input("🎥 対象動画URLを入力してください: ").strip()
        if "watch?v=" not in video_url:
            print("❌ URL形式が不正です")
            continue
        video_id = video_url.split("watch?v=")[-1]
        title = next((v["title"] for v in videos if v["videoId"] == video_id), "コメントシート")
        comments = get_all_comments(video_id)
        print(f"💬 {len(comments)}件のコメントを取得しました。")

        sheet_name = f"{channel_title}_{title}"
        write_comments_to_sheet(sh, sheet_name, comments)
        print(f"📝 シート『{sheet_name[:100]}』にコメントを保存しました。")


if __name__ == "__main__":
    main()
