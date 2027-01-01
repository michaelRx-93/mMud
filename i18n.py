"""Minimal i18n for mMud's GUI strings.

A tiny translation table keyed by the English source string, four
languages (English, Traditional Chinese, Japanese, Korean), live switching
through registered listeners, and the choice persisted to the per-user
config directory.  Server-provided text is never translated.
"""

from __future__ import annotations

from typing import Callable

from settings import get_setting, set_setting

#: (code, native name) pairs shown in the language menu.
LANGUAGES: list[tuple[str, str]] = [
    ("en", "English"),
    ("zh_TW", "繁體中文"),
    ("ja", "日本語"),
    ("ko", "한국어"),
]

TRANSLATIONS: dict[str, dict[str, str]] = {
    # -- menus / toolbar ---------------------------------------------------
    "&File": {"zh_TW": "&檔案", "ja": "&ファイル", "ko": "&파일"},
    "&Options": {"zh_TW": "&選項", "ja": "&オプション", "ko": "&옵션"},
    "&View": {"zh_TW": "&檢視", "ja": "&表示", "ko": "&보기"},
    "&Help": {"zh_TW": "&說明", "ja": "&ヘルプ", "ko": "&도움말"},
    "New Session Window": {
        "zh_TW": "新增連線視窗", "ja": "新しいセッション ウィンドウ", "ko": "새 세션 창",
    },
    "Connect...": {"zh_TW": "連線...", "ja": "接続...", "ko": "연결..."},
    "Reconnect": {"zh_TW": "重新連線", "ja": "再接続", "ko": "다시 연결"},
    "Disconnect": {"zh_TW": "中斷連線", "ja": "切断", "ko": "연결 해제"},
    "Exit": {"zh_TW": "離開", "ja": "終了", "ko": "종료"},
    "Background Color...": {"zh_TW": "背景顏色...", "ja": "背景色...", "ko": "배경 색..."},
    "Foreground Mapping...": {
        "zh_TW": "前景對應...", "ja": "前景カラー マッピング...", "ko": "전경 매핑...",
    },
    "Hotkeys...": {"zh_TW": "快捷鍵...", "ja": "ホットキー...", "ko": "단축키..."},
    "Keyword Responses...": {
        "zh_TW": "關鍵字回應...", "ja": "キーワード応答...", "ko": "키워드 응답...",
    },
    "Profiles...": {"zh_TW": "設定檔...", "ja": "プロファイル...", "ko": "프로필..."},
    "Clear Output": {"zh_TW": "清除輸出", "ja": "出力を消去", "ko": "출력 지우기"},
    "About mMud": {"zh_TW": "關於 mMud", "ja": "mMud について", "ko": "mMud 정보"},
    "Auto-scroll": {"zh_TW": "自動捲動", "ja": "自動スクロール", "ko": "자동 스크롤"},
    "New Window": {"zh_TW": "新視窗", "ja": "新しい ウィンドウ", "ko": "새 창"},
    "Clear": {"zh_TW": "清除", "ja": "消去", "ko": "지우기"},
    "Colors...": {"zh_TW": "顏色...", "ja": "カラー...", "ko": "색..."},
    "Background...": {"zh_TW": "背景...", "ja": "背景...", "ko": "배경..."},
    "Language": {"zh_TW": "語言", "ja": "言語", "ko": "언어"},
    # -- pane / dialogs ------------------------------------------------------
    "Type a command and press Enter": {
        "zh_TW": "輸入指令後按 Enter", "ja": "コマンドを入力して Enter", "ko": "명령 입력 후 Enter",
    },
    "Connect to MUD": {"zh_TW": "連線到 MUD", "ja": "MUD に接続", "ko": "MUD에 연결"},
    "Host:": {"zh_TW": "主機:", "ja": "ホスト:", "ko": "호스트:"},
    "Port:": {"zh_TW": "埠號:", "ja": "ポート:", "ko": "포트:"},
    "Transport:": {"zh_TW": "傳輸:", "ja": "トランスポート:", "ko": "전송:"},
    "Username:": {"zh_TW": "使用者:", "ja": "ユーザー名:", "ko": "사용자 이름:"},
    "Password:": {"zh_TW": "密碼:", "ja": "パスワード:", "ko": "비밀번호:"},
    "Key file:": {"zh_TW": "金鑰檔案:", "ja": "キー ファイル:", "ko": "키 파일:"},
    "e.g. mud.example.org": {"ja": "例: mud.example.org", "ko": "예: mud.example.org"},
    "optional private key path": {
        "zh_TW": "選私有金鑰路徑", "ja": "任意:秘密鍵のパス", "ko": "선택: 비공개 키 경로",
    },
    "OK": {"zh_TW": "確定", "ja": "OK", "ko": "확인"},
    "Cancel": {"zh_TW": "取消", "ja": "キャンセル", "ko": "취소"},
    "Apply": {"zh_TW": "套用", "ja": "適用", "ko": "적용"},
    "Saved Profiles:": {"zh_TW": "已儲存設定檔:", "ja": "保存済みプロファイル:", "ko": "저장된 프로필:"},
    "Double-click a profile below to connect to it.": {
        "zh_TW": "雙擊下方設定檔即可連線。", "ja": "下のプロファイルをダブルクリックで接続。",
        "ko": "아래 프로필을 더블클릭하면 연결합니다.",
    },
    "Title:": {"zh_TW": "標題:", "ja": "タイトル:", "ko": "제목:"},
    "Character:": {"zh_TW": "角色:", "ja": "キャラクター:", "ko": "캐릭터:"},
    "SSH user:": {"zh_TW": "SSH 使用者:", "ja": "SSH ユーザー:", "ko": "SSH 사용자:"},
    "SSH pass:": {"zh_TW": "SSH 密碼:", "ja": "SSH パスワード:", "ko": "SSH 비밀번호:"},
    "SSH key:": {"zh_TW": "SSH 金鑰:", "ja": "SSH キー:", "ko": "SSH 키:"},
    "New": {"zh_TW": "新增", "ja": "新規", "ko": "새로 만들기"},
    "Copy": {"zh_TW": "複製", "ja": "コピー", "ko": "복사"},
    "Delete": {"zh_TW": "刪除", "ja": "削除", "ko": "삭제"},
    "Connect": {"zh_TW": "連線", "ja": "接続", "ko": "연결"},
    "Notes": {"zh_TW": "備註", "ja": "メモ", "ko": "메모"},
    "Connection": {"zh_TW": "連線", "ja": "コネクション", "ko": "연결"},
    "Hotkeys": {"zh_TW": "快捷鍵", "ja": "ホットキー", "ko": "단축키"},
    "Name": {"zh_TW": "名稱", "ja": "名前", "ko": "이름"},
    "Command (one per line)": {
        "zh_TW": "指令(每行一個)", "ja": "コマンド(1行に1つ)", "ko": "명령(줄당 하나)",
    },
    "commands sent, top to bottom": {
        "zh_TW": "由上而下傳送的指令", "ja": "上から順に送信されるコマンド",
        "ko": "위에서 아래로 보내지는 명령",
    },
    "Keyword Responses": {"zh_TW": "關鍵字回應", "ja": "キーワード応答", "ko": "키워드 응답"},
    "Keyword": {"zh_TW": "關鍵字", "ja": "キーワード", "ko": "키워드"},
    "Response": {"zh_TW": "回應", "ja": "応答", "ko": "응답"},
    "Add Row": {"zh_TW": "新增列", "ja": "行を追加", "ko": "행 추가"},
    "Add timer": {"zh_TW": "新增計時器", "ja": "タイマーを追加", "ko": "타이머 추가"},
    "Select a timer": {"zh_TW": "選擇計時器", "ja": "タイマーを選択", "ko": "타이머 선택"},
    "Add a timer": {"zh_TW": "新增計時器", "ja": "タイマーを追加", "ko": "타이머 추가"},
    "Start/Stop the selected timer": {
        "zh_TW": "開始/停止選取的計時器",
        "ja": "選択中のタイマーを開始/停止",
        "ko": "선택한 타이머 시작/중지",
    },
    "Delete Row": {"zh_TW": "刪除列", "ja": "行を削除", "ko": "행 삭제"},
    "Foreground Mapping": {"zh_TW": "前景對應", "ja": "前景マッピング", "ko": "전경 매핑"},
    "Dark page": {"zh_TW": "深色頁面", "ja": "ダーク ページ", "ko": "어두운 페이지"},
    "Light page": {"zh_TW": "淺色頁面", "ja": "ライト ページ", "ko": "밝은 페이지"},
    "Reverse Bright/Dim": {"zh_TW": "反轉明亮/昏暗", "ja": "明暗を反転", "ko": "밝기/어둠 반전"},
    "Set colors to default": {"zh_TW": "顏色重設", "ja": "既定色に戻す", "ko": "기본색으로"},
    "About": {"zh_TW": "關於", "ja": "情報", "ko": "정보"},
    # -- triggers / timers / font / right-click paste ------------------------
    "Triggers...": {"zh_TW": "觸發器...", "ja": "トリガー...", "ko": "트리거..."},
    "Triggers": {"zh_TW": "觸發器", "ja": "トリガー", "ko": "트리거"},
    "ON Input...": {
        "zh_TW": "輸入觸發器...", "ja": "入力トリガー...", "ko": "입력 트리거...",
    },
    "ON Input": {"zh_TW": "輸入觸發器", "ja": "入力トリガー", "ko": "입력 트리거"},
    "Kind": {"zh_TW": "類型", "ja": "種類", "ko": "종류"},
    "Edit States...": {
        "zh_TW": "編輯狀態...", "ja": "状態を編集...", "ko": "상태 편집...",
    },
    "Trigger States": {
        "zh_TW": "觸發器狀態", "ja": "トリガー状態", "ko": "트리거 상태",
    },
    "Gauges...": {"zh_TW": "狀態條...", "ja": "ゲージ...", "ko": "게이지..."},
    "Gauges": {"zh_TW": "狀態條", "ja": "ゲージ", "ko": "게이지"},
    "Label": {"zh_TW": "標籤", "ja": "ラベル", "ko": "라벨"},
    "Max": {"zh_TW": "上限", "ja": "最大", "ko": "최대"},
    "Speedwalk...": {
        "zh_TW": "快速行走...", "ja": "スピードウォーク...", "ko": "스피드워크...",
    },
    "Speedwalk": {"zh_TW": "快速行走", "ja": "スピードウォーク", "ko": "스피드워크"},
    "Speed (ms per direction):": {
        "zh_TW": "速度(每方向毫秒):", "ja": "速度(方向あたりミリ秒):",
        "ko": "속도(방향당 밀리초):",
    },
    "Directions": {"zh_TW": "方向", "ja": "方向", "ko": "방향"},
    "Timers...": {"zh_TW": "計時器...", "ja": "タイマー...", "ko": "타이머..."},
    "Timers": {"zh_TW": "計時器", "ja": "タイマー", "ko": "타이머"},
    "Font...": {"zh_TW": "字型...", "ja": "フォント...", "ko": "글꼴..."},
    "Font": {"zh_TW": "字型", "ja": "フォント", "ko": "글꼴"},
    "Font:": {"zh_TW": "字型:", "ja": "フォント:", "ko": "글꼴:"},
    "Size:": {"zh_TW": "大小:", "ja": "サイズ:", "ko": "크기:"},
    "Text colour:": {"zh_TW": "文字顏色:", "ja": "文字色:", "ko": "글자 색:"},
    "Pick colour...": {"zh_TW": "選擇顏色...", "ja": "色を選択...", "ko": "색 선택..."},
    "Automatic colour": {"zh_TW": "自動顏色", "ja": "自動色", "ko": "자동 색"},
    "Use system default size": {
        "zh_TW": "使用系統預設大小", "ja": "システム既定のサイズを使用", "ko": "시스템 기본 크기 사용",
    },
    "(System default)": {"zh_TW": "(系統預設)", "ja": "(システム既定)", "ko": "(시스템 기본)"},
    "Enabled": {"zh_TW": "啟用", "ja": "有効", "ko": "사용"},
    "Seconds": {"zh_TW": "秒數", "ja": "秒", "ko": "초"},
    "Pattern": {"zh_TW": "模式", "ja": "パターン", "ko": "패턴"},
    "Command": {"zh_TW": "指令", "ja": "コマンド", "ko": "명령"},
    "Start": {"zh_TW": "開始", "ja": "開始", "ko": "시작"},
    "Stop": {"zh_TW": "停止", "ja": "停止", "ko": "정지"},
    "Right-click Pastes Clipboard": {
        "zh_TW": "右鍵貼上剪貼簿", "ja": "右クリックでクリップボードを貼り付け", "ko": "오른쪽 클릭으로 클립보드 붙여넣기",
    },
    "Timer {name} fired.": {
        "zh_TW": "計時器 {name} 觸發。", "ja": "タイマー {name} が発火しました。", "ko": "타이머 {name} 실행됨.",
    },
    # -- status strings -------------------------------------------------------
    "Disconnected.": {"zh_TW": "未連線。", "ja": "切断状態。", "ko": "연결 해제됨."},
    "Session ended - reconnecting...": {
        "zh_TW": "連線已結束 - 重新連線中...", "ja": "セッション終了 - 再接続中...",
        "ko": "세션 종료 - 다시 연결 중...",
    },
    "Not connected - use File -> Connect...": {
        "zh_TW": "未連線 - 請使用 檔案 -> 連線...", "ja": "未接続 - ファイル -> 接続 を使用...",
        "ko": "연결 안 됨 - 파일 -> 연결 사용...",
    },
    "Connecting to {host}:{port} ({transport}) ...": {
        "zh_TW": "正在連線到 {host}:{port} ({transport}) ...",
        "ja": "{host}:{port} ({transport}) に接続中 ...",
        "ko": "{host}:{port} ({transport}) 에 연결 중 ...",
    },
    "Connected to {host}:{port}.": {
        "zh_TW": "已連線到 {host}:{port}。", "ja": "{host}:{port} に接続しました。",
        "ko": "{host}:{port} 에 연결됨.",
    },
    "Connected to {host}:{port} via SSH.": {
        "zh_TW": "已透過 SSH 連線到 {host}:{port}。", "ja": "{host}:{port} に SSH で接続しました。",
        "ko": "{host}:{port} 에 SSH로 연결됨.",
    },
    "Connection closed by the server.": {
        "zh_TW": "連線被伺服器關閉。", "ja": "サーバーにより接続が閉じられました。",
        "ko": "서버가 연결을 닫았습니다.",
    },
    "Failed to send command: {error}": {
        "zh_TW": "傳送指令失敗: {error}", "ja": "コマンド送信失敗: {error}",
        "ko": "명령 전송 실패: {error}",
    },
    "Could not connect: {error}": {
        "zh_TW": "無法連線: {error}", "ja": "接続できませんでした: {error}",
        "ko": "연결할 수 없습니다: {error}",
    },
    "Server is not sending UTF-8; fell back to {encoding}.": {
        "zh_TW": "伺服器未使用 UTF-8;已改用 {encoding}。",
        "ja": "サーバーが UTF-8 でないため {encoding} を使用します。",
        "ko": "서버가 UTF-8이 아니므로 {encoding} 을(를) 사용합니다.",
    },
    "Connection error: {error}": {
        "zh_TW": "連線錯誤: {error}", "ja": "接続エラー: {error}", "ko": "연결 오류: {error}",
    },
    "Connection error while reading.": {
        "zh_TW": "讀取時發生連線錯誤。", "ja": "読み取り中に接続エラー。", "ko": "읽기 중 연결 오류.",
    },
    "Failed to start the network thread.": {
        "zh_TW": "啟動網路執行緒失敗。", "ja": "ネットワークスレッドの起動に失敗しました。",
        "ko": "네트워크 스레드 시작 실패.",
    },
    "Macros...": {"zh_TW": "巨集...", "ja": "マクロ...", "ko": "매크로..."},
    "Macros": {"zh_TW": "巨集", "ja": "マクロ", "ko": "매크로"},
    "Keys": {"zh_TW": "按鍵", "ja": "キー", "ko": "키"},
    "Log Session": {
        "zh_TW": "工作階段記錄", "ja": "セッション記録", "ko": "세션 기록",
    },
    "Log Timestamps": {
        "zh_TW": "記錄時間戳記", "ja": "タイムスタンプを記録", "ko": "타임스탬프 기록",
    },
    "Log Raw (keep ANSI)": {
        "zh_TW": "原始記錄(保留 ANSI)", "ja": "生ログ(ANSI 保持)", "ko": "원본 기록(ANSI 유지)",
    },
    "Logging to {path}.": {
        "zh_TW": "記錄至 {path}。", "ja": "{path} に記録します。", "ko": "{path} 에 기록합니다.",
    },
    "Could not start session logging.": {
        "zh_TW": "無法啟動工作階段記錄。", "ja": "セッション記録を開始できませんでした。",
        "ko": "세션 기록을 시작할 수 없습니다.",
    },
    "Session logging stopped.": {
        "zh_TW": "工作階段記錄已停止。", "ja": "セッション記録を停止しました。",
        "ko": "세션 기록이 중지되었습니다.",
    },
    "Connection lost - reconnecting in {seconds}s...": {
        "zh_TW": "連線遺失 - {seconds} 秒後重新連線...",
        "ja": "切断 - {seconds} 秒後に再接続します...",
        "ko": "연결 끊김 - {seconds}초 후 다시 연결...",
    },
    "Alarm fired.": {
        "zh_TW": "警報已觸發。", "ja": "アラームが発火しました。", "ko": "알람 발동.",
    },
    "Auto-reconnect in {seconds}s...": {
        "zh_TW": "{seconds} 秒後自動重連...",
        "ja": "{seconds} 秒後に自動再接続...",
        "ko": "{seconds}초 후 자동 재연결...",
    },
    "Connection lost": {
        "zh_TW": "連線遺失", "ja": "切断", "ko": "연결 끊김",
    },
    "The server closed the connection.": {
        "zh_TW": "伺服器關閉了連線。", "ja": "サーバーが接続を閉じました。",
        "ko": "서버가 연결을 닫았습니다.",
    },
    "Connect to:": {
        "zh_TW": "連線至:", "ja": "接続先:", "ko": "연결:",
    },
    "Close this session window": {
        "zh_TW": "關閉此session視窗", "ja": "このセッション窓を閉じる",
        "ko": "이 세션 창 닫기",
    },
    "Close program": {
        "zh_TW": "關閉程式", "ja": "プログラム終了", "ko": "프로그램 닫기",
    },
    "Recent commands": {
        "zh_TW": "最近指令", "ja": "最近のコマンド", "ko": "최근 명령",
    },
    "(no commands yet)": {
        "zh_TW": "（尚無指令）", "ja": "（コマンドなし）", "ko": "（명령 없음）",
    },
    "Start Logging...": {
        "zh_TW": "開始記錄...", "ja": "記録開始...", "ko": "기록 시작...",
    },
    "Stop Logging": {
        "zh_TW": "停止記錄", "ja": "記録停止", "ko": "기록 중지",
    },
    "Save log file": {
        "zh_TW": "儲存記錄檔案", "ja": "ログファイルを保存", "ko": "로그 파일 저장",
    },
    "SSH user auth": {
        "zh_TW": "SSH 使用者驗證", "ja": "SSHユーザー認証", "ko": "SSH 사용자 인증",
    },
    "Check/Test": {
        "zh_TW": "檢查/測試", "ja": "チェック/テスト", "ko": "검사/테스트",
    },
    "Connection test": {
        "zh_TW": "連線測試", "ja": "接続テスト", "ko": "연결 테스트",
    },
    "Handshake": {
        "zh_TW": "交握", "ja": "ハンドシェイク", "ko": "핸드셰이크",
    },
    "reachable": {
        "zh_TW": "可達", "ja": "到達可能", "ko": "도달 가능",
    },
    "blocked or unreachable": {
        "zh_TW": "被封鎖或無法連線", "ja": "ブロックまたは到達不可",
        "ko": "차단되었거나 도달 불가",
    },
    "no SSH banner on the port": {
        "zh_TW": "該連接埠沒有 SSH banner", "ja": "ポートに SSH バナーがありません",
        "ko": "포트에 SSH 배너 없음",
    },
    "OK": {"zh_TW": "正常", "ja": "正常", "ko": "정상"},
    "Failed": {"zh_TW": "失敗", "ja": "失敗", "ko": "실패"},
    "Auto-reconnect after an unexpected disconnect": {
        "zh_TW": "意外斷線後自動重連", "ja": "予期しない切断後に自動再接続",
        "ko": "예기치 않은 끊김 후 자동 재연결",
    },
    "Background Image...": {
        "zh_TW": "背景圖片...", "ja": "背景画像...", "ko": "배경 이미지...",
    },
    "Background Image": {
        "zh_TW": "背景圖片", "ja": "背景画像", "ko": "배경 이미지",
    },
    "Image file:": {
        "zh_TW": "圖片檔案:", "ja": "画像ファイル:", "ko": "이미지 파일:",
    },
    "Browse...": {
        "zh_TW": "瀏覽...", "ja": "参照...", "ko": "찾아보기...",
    },
    "Fit mode:": {
        "zh_TW": "縮放模式:", "ja": "表示モード:", "ko": "축소 모드:",
    },
    "Fill (cover, crop)": {
        "zh_TW": "填滿(裁剪)", "ja": "埋め(切り抜き)", "ko": "채움(잘라내기)",
    },
    "Fit (whole image)": {
        "zh_TW": "完整顯示", "ja": "全体表示", "ko": "전체 표시",
    },
    "Stretch": {"zh_TW": "拉伸", "ja": "引き伸ばし", "ko": "늘이기"},
    "Terminal transparency:": {
        "zh_TW": "終端透明度:", "ja": "ターミナル透明度:", "ko": "터미널 투명도:",
    },
    "Select background image": {
        "zh_TW": "選擇背景圖片", "ja": "背景画像を選択", "ko": "배경 이미지 선택",
    },
}

_current = "en"
_listeners: list[Callable[[], None]] = []


def tr(key: str, **kwargs) -> str:
    """Translate *key*; ``kwargs`` fill ``{placeholders}`` in the text."""
    table = TRANSLATIONS.get(key)
    if table is None:
        text = key
    else:
        text = table.get(_current) or table.get("en") or key
    return text.format(**kwargs) if kwargs else text


def language() -> str:
    return _current


def on_language_change(callback: Callable[[], None]) -> None:
    _listeners.append(callback)


def set_language(code: str) -> None:
    """Switch language, persist the choice and notify listeners."""
    global _current
    if code not in {c for c, _ in LANGUAGES} or code == _current:
        return
    _current = code
    save_language()
    for listener in list(_listeners):
        listener()


def load_language() -> None:
    """Apply the persisted language at startup (missing = English)."""
    global _current
    code = get_setting("language")
    if isinstance(code, str) and code in {c for c, _ in LANGUAGES}:
        _current = code


def save_language() -> None:
    set_setting("language", _current)