import os
import re
import json
import time
import tempfile
from datetime import datetime, timedelta
import streamlit as st
from github import Github, GithubException
from google import genai
from google.genai import types

st.set_page_config(
    page_title="시공기술사 노트 아카이브",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------------- 모던 & 미니멀 + 답안지 시트 커스텀 CSS ----------------
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 3.8rem;
        padding-bottom: 3rem;
        max-width: 1320px;
    }

    h1 {
        font-weight: 700 !important;
        letter-spacing: -0.03em !important;
        font-size: 1.8rem !important;
        color: #111827 !important;
        margin-bottom: 0.15rem !important;
    }
    h2, h3, h4 {
        font-weight: 600 !important;
        letter-spacing: -0.02em !important;
        color: #1f2937 !important;
    }

    .app-subtitle {
        color: #6b7280;
        font-size: 0.9rem;
        margin-bottom: 0.8rem;
    }

    .auth-badge {
        display: inline-block;
        padding: 6px 12px;
        border-radius: 999px;
        background-color: #f3f4f6;
        border: 1px solid #d1d5db;
        color: #111827;
        font-size: 0.8rem;
        font-weight: 600;
        margin-top: 4px;
    }

    .stTabs [data-baseweb="tab-list"] {
        gap: 1.5rem;
        border-bottom: 1px solid #e5e7eb;
        margin-bottom: 1.25rem;
    }
    .stTabs [data-baseweb="tab"] {
        font-size: 0.95rem;
        font-weight: 500;
        color: #6b7280;
        padding: 0.6rem 0.2rem;
        border-bottom: 2px solid transparent;
    }
    .stTabs [aria-selected="true"] {
        color: #111827 !important;
        font-weight: 600 !important;
        border-bottom: 2px solid #111827 !important;
    }

    /* 파일 업로드(드래그 앤 드롭) 영역 */
    [data-testid="stFileUploaderDropzone"] {
        min-height: 110px !important;
        padding: 20px 24px !important;
        border: 1.5px dashed #cbd5e1 !important;
        border-radius: 12px !important;
        background-color: #f8fafc !important;
        transition: all 0.15s ease;
    }
    [data-testid="stFileUploaderDropzone"]:hover {
        background-color: #f1f5f9 !important;
        border-color: #334155 !important;
    }

    /* 기본 바둑판 칩 목록 숨기기 */
    [data-testid="stFileUploader"] section + div,
    [data-testid="stFileUploader"] ul {
        display: none !important;
    }

    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 500;
        font-size: 0.86rem;
        border: 1px solid #e5e7eb;
        transition: all 0.15s ease;
    }
    .stButton > button[kind="primary"] {
        background-color: #111827;
        border-color: #111827;
        color: #ffffff;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #374151;
        border-color: #374151;
    }
    .stButton > button[kind="secondary"] {
        background-color: #ffffff;
        color: #374151;
    }
    .stButton > button[kind="secondary"]:hover {
        background-color: #f9fafb;
        border-color: #9ca3af;
        color: #111827;
    }

    .sidebar-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #6b7280;
        margin-bottom: 0.5rem;
    }

    /* 실제 시공기술사 답안지 스타일 컨테이너 */
    .answer-sheet {
        background-color: #ffffff;
        border: 1.5px solid #cbd5e1;
        border-radius: 4px;
        box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
        padding: 28px 34px 36px 38px;
        position: relative;
        background-image: linear-gradient(to bottom, transparent 31px, rgba(226, 232, 240, 0.45) 32px);
        background-size: 100% 32px;
    }
    .answer-sheet::before {
        content: "";
        position: absolute;
        top: 0;
        bottom: 0;
        left: 20px;
        width: 1px;
        background-color: rgba(239, 68, 68, 0.35);
    }
    .sheet-header-table {
        width: 100%;
        border-collapse: collapse;
        margin-bottom: 20px;
        background: #f8fafc;
        border: 1px solid #94a3b8;
        font-size: 0.86rem;
    }
    .sheet-header-table td {
        border: 1px solid #cbd5e1;
        padding: 6px 10px;
        color: #1e293b;
    }
    .sheet-header-table td.label {
        background: #e2e8f0;
        font-weight: 600;
        width: 12%;
        text-align: center;
        color: #334155;
    }

    .svg-card {
        background: #ffffff;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        padding: 16px;
        margin: 14px 0;
        text-align: center;
        overflow-x: auto;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# ---------------- 상단 헤더 & 우측 엑세스 코드 ----------------
head_left, head_right = st.columns([3.4, 1.2])
with head_left:
    st.markdown("# 시공기술사 마스터 노트")
    st.markdown('<div class="app-subtitle">9대 공종 · 대/중/소 계층형 아카이브 · 5대 고정 답안지</div>', unsafe_allow_html=True)

correct_pw = st.secrets.get("APP_PASSWORD", "")
with head_right:
    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
    if st.session_state.get("authenticated", False):
        st.markdown('<div style="text-align:right;"><span class="auth-badge">인증 완료</span></div>', unsafe_allow_html=True)
        is_authed = True
    else:
        user_pw = st.text_input(
            "엑세스 코드",
            type="password",
            placeholder="엑세스 코드 입력",
            label_visibility="collapsed",
            key="top_pw_input"
        )
        if correct_pw and user_pw == correct_pw:
            st.session_state["authenticated"] = True
            st.rerun()
        is_authed = False

if not correct_pw or not is_authed:
    st.info("우측 상단에 엑세스 코드를 입력해 주세요.")
    st.stop()

# ---------------- API 및 GitHub 연결 ----------------
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
gh = Github(st.secrets["GITHUB_TOKEN"])
repo = gh.get_repo(st.secrets["GITHUB_REPO"])
NOTES_FOLDER = "master_notes"
TRASH_FOLDER = ".trash"
MEMOS_JSON_PATH = "memos.json"
TRASH_RETENTION_DAYS = 7

STANDARD_CATEGORIES = [
    "01_총론_관리",
    "02_가설공사",
    "03_토공사_기초",
    "04_철근콘크리트",
    "05_철골공사",
    "06_조적_석공사",
    "07_방수_방습",
    "08_커튼월_창호",
    "09_마감_특수",
]

# ---------------- 캐시 기반 GitHub 조회 (속도 최적화) ----------------
@st.cache_data(ttl=300, show_spinner=False)
def list_saved_notes_cached():
    results = []
    def _walk(folder_path):
        try:
            items = repo.get_contents(folder_path)
            for item in items:
                if item.type == "dir":
                    _walk(item.path)
                elif item.name.endswith(".md"):
                    results.append({
                        "path": item.path,
                        "name": item.name,
                        "sha": item.sha,
                        "content": item.decoded_content.decode("utf-8"),
                    })
        except GithubException:
            pass
    _walk(NOTES_FOLDER)
    return sorted(results, key=lambda x: x["path"])

@st.cache_data(ttl=300, show_spinner=False)
def list_trash_files_cached():
    try:
        items = repo.get_contents(TRASH_FOLDER)
        return sorted(
            [
                {
                    "path": c.path,
                    "name": c.name,
                    "sha": c.sha,
                    "content": c.decoded_content.decode("utf-8"),
                }
                for c in items if c.name.endswith(".md")
            ],
            key=lambda x: x["name"],
            reverse=True,
        )
    except GithubException:
        return []

def clear_github_cache():
    list_saved_notes_cached.clear()
    list_trash_files_cached.clear()

# ---------------- 공통 헬퍼 함수 ----------------
def call_gemini_with_retry(contents, config, model="gemini-3.5-flash-lite", max_retries=4):
    for attempt in range(max_retries):
        try:
            return client.models.generate_content(
                model=model,
                contents=contents,
                config=config
            )
        except Exception as e:
            err_msg = str(e)
            if any(code in err_msg for code in ["503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED"]):
                wait_sec = 6 * (attempt + 1)
                if attempt < max_retries - 1:
                    st.toast(f"서버 혼잡으로 {wait_sec}초 후 재시도합니다 ({attempt+1}/{max_retries})")
                    time.sleep(wait_sec)
                    continue
            raise e

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]+', "", name).strip()
    name = re.sub(r"\s+", "_", name)
    return name[:50] if name else "미분류_주제"

def get_file_from_github(path: str):
    try:
        file_content = repo.get_contents(path)
        return file_content.decoded_content.decode("utf-8"), file_content.sha
    except GithubException:
        return "", None

def save_note_to_github(path: str, content: str, sha: str = None, message: str = "Update file"):
    if sha:
        repo.update_file(path, message, content, sha)
    else:
        repo.create_file(path, message, content)
    clear_github_cache()

def parse_level(path: str):
    parts = path.replace(f"{NOTES_FOLDER}/", "").split("/")
    if len(parts) >= 3:
        return parts[0], parts[1], parts[2].replace(".md", "")
    elif len(parts) == 2:
        return parts[0], "기타", parts[1].replace(".md", "")
    return "기존노트", "기타", parts[0].replace(".md", "")

# ---------------- 휴지통(7일 보관 · 자동 영구 삭제 · 복구) ----------------
def encode_trash_name(orig_path: str) -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    rel = orig_path.replace(f"{NOTES_FOLDER}/", "")
    safe_rel = rel.replace("/", "__")
    return f"{TRASH_FOLDER}/{date_str}_{safe_rel}"

def decode_trash_info(trash_name: str):
    m = re.match(r"^(\d{8})_(.+)$", trash_name)
    if not m:
        return None, trash_name
    date_str, safe_rel = m.group(1), m.group(2)
    del_date = datetime.strptime(date_str, "%Y%m%d")
    orig_rel = safe_rel.replace("__", "/")
    return del_date, f"{NOTES_FOLDER}/{orig_rel}"

def move_to_trash(target_files: list, label: str):
    for f in target_files:
        trash_path = encode_trash_name(f["path"])
        _, existing_sha = get_file_from_github(trash_path)
        if existing_sha:
            repo.update_file(trash_path, f"Move to trash ({label}): {f['path']}", f["content"], existing_sha)
        else:
            repo.create_file(trash_path, f"Move to trash ({label}): {f['path']}", f["content"])
        repo.delete_file(f["path"], f"Trash deleted ({label}): {f['path']}", f["sha"])
    clear_github_cache()

def cleanup_expired_trash():
    now = datetime.now()
    deleted_any = False
    for tf in list_trash_files_cached():
        del_date, _ = decode_trash_info(tf["name"])
        if del_date and (now - del_date) >= timedelta(days=TRASH_RETENTION_DAYS):
            try:
                repo.delete_file(tf["path"], f"Auto-purge after {TRASH_RETENTION_DAYS} days: {tf['name']}", tf["sha"])
                deleted_any = True
            except GithubException:
                pass
    if deleted_any:
        clear_github_cache()

def restore_from_trash(trash_file: dict):
    _, orig_path = decode_trash_info(trash_file["name"])
    _, existing_sha = get_file_from_github(orig_path)
    if existing_sha:
        repo.update_file(orig_path, f"Restore from trash: {orig_path}", trash_file["content"], existing_sha)
    else:
        repo.create_file(orig_path, f"Restore from trash: {orig_path}", trash_file["content"])
    repo.delete_file(trash_file["path"], f"Removed from trash after restore: {trash_file['name']}", trash_file["sha"])
    clear_github_cache()
    return orig_path

# ---------------- 팝업 다이얼로그 ----------------
@st.dialog("이동 확인")
def confirm_move_dialog(target_label: str, major: str, mid: str = None, note_path: str = None):
    st.markdown(f"**{target_label}** 분류로 이동하시겠습니까?")
    st.caption("팝업 바깥을 클릭하거나 'No'를 누르면 취소되고 목록으로 돌아갑니다.")
    st.markdown("")
    c_yes, c_no = st.columns(2)
    with c_yes:
        if st.button("Yes (이동)", type="primary", use_container_width=True):
            st.session_state["sel_major"] = major
            if mid:
                st.session_state["sel_mid"] = mid
            if note_path:
                st.session_state["selected_note_path"] = note_path
                st.session_state["edit_mode"] = False
            st.session_state["confirm_delete_file"] = None
            st.session_state["confirm_bulk_delete"] = None
            st.toast(f"'{target_label}' 선택 완료 — 상단 '노트 보관함' 탭을 눌러 확인하세요.")
            st.rerun()
    with c_no:
        if st.button("No (취소)", type="secondary", use_container_width=True):
            st.rerun()

def load_memos():
    raw, sha = get_file_from_github(MEMOS_JSON_PATH)
    if not raw:
        return [], sha
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else [], sha
    except json.JSONDecodeError:
        return [], sha

def save_memos(memos_list: list, sha: str = None):
    content = json.dumps(memos_list, ensure_ascii=False, indent=2)
    if sha:
        repo.update_file(MEMOS_JSON_PATH, "Update personal memos", content, sha)
    else:
        repo.create_file(MEMOS_JSON_PATH, "Update personal memos", content)

@st.dialog("메모 삭제 확인")
def confirm_delete_memo_dialog(memo_idx: int, memo_title: str):
    st.markdown(f"**'{memo_title}'** 메모를 삭제하시겠습니까?")
    c_yes, c_no = st.columns(2)
    with c_yes:
        if st.button("삭제", type="primary", use_container_width=True):
            memos, sha = load_memos()
            if 0 <= memo_idx < len(memos):
                memos.pop(memo_idx)
                save_memos(memos, sha)
                st.session_state["memos_loaded"] = False
                st.toast(f"'{memo_title}' 삭제 완료")
            st.rerun()
    with c_no:
        if st.button("취소", type="secondary", use_container_width=True):
            st.rerun()

# ---------------- 앱 진입 시 7일 경과 휴지통 자동 정리 ----------------
if "trash_cleaned_once" not in st.session_state:
    cleanup_expired_trash()
    st.session_state["trash_cleaned_once"] = True

# ---------------- 좌측 사이드바: 개인 메모장 (2열×10줄 스크롤 · × 삭제 확인) ----------------
with st.sidebar:
    st.markdown('<div class="sidebar-label">Personal Memo</div>', unsafe_allow_html=True)

    if not st.session_state.get("memos_loaded", False):
        m_list, m_sha = load_memos()
        st.session_state["memos_list"] = m_list
        st.session_state["memos_sha"] = m_sha
        st.session_state["memos_loaded"] = True

    if "memo_draft" not in st.session_state:
        st.session_state["memo_draft"] = ""

    memo_val = st.text_area(
        "개인 메모",
        value=st.session_state["memo_draft"],
        height=180,
        placeholder="암기 팁, 오답 체크 등을 입력 후 저장하세요.",
        label_visibility="collapsed",
        key="memo_input_area"
    )

    if st.button("메모 저장", type="primary", use_container_width=True):
        text_clean = memo_val.strip()
        if text_clean:
            memos, sha = load_memos()
            now_str = datetime.now().strftime("%m/%d %H:%M")
            memos.insert(0, {"text": text_clean, "date": now_str})
            save_memos(memos, sha)
            st.session_state["memos_loaded"] = False
            st.session_state["memo_draft"] = ""
            st.toast("메모가 목록에 저장되었습니다.")
            st.rerun()
        else:
            st.warning("저장할 내용을 입력해 주세요.")

    memos = st.session_state.get("memos_list", [])
    st.markdown(f"<hr style='margin: 0.7rem 0 0.5rem 0;'><div class='sidebar-label'>저장된 메모 ({len(memos)})</div>", unsafe_allow_html=True)

    if not memos:
        st.caption("저장된 메모가 없습니다.")
    else:
        with st.container(height=460, border=False):
            for row_start in range(0, len(memos), 2):
                col_l, col_r = st.columns(2, gap="small")
                for offset, col in enumerate([col_l, col_r]):
                    idx = row_start + offset
                    if idx >= len(memos):
                        continue
                    item = memos[idx]
                    full_text = item.get("text", "")
                    first_line = full_text.splitlines()[0] if full_text.splitlines() else "메모"
                    short_title = first_line[:8] + ".." if len(first_line) > 8 else first_line

                    with col:
                        b_col, x_col = st.columns([3.2, 1], gap="small")
                        with b_col:
                            if st.button(short_title, key=f"memo_open_{idx}", help=full_text, use_container_width=True):
                                st.session_state["memo_draft"] = full_text
                                st.rerun()
                        with x_col:
                            if st.button("×", key=f"memo_del_{idx}", help="메모 삭제", use_container_width=True):
                                confirm_delete_memo_dialog(idx, short_title)

# ---------------- Gemini 분석 & 5대 카테고리 합성 ----------------
def analyze_and_classify(gemini_file, filename: str) -> dict:
    prompt = f"""
    이 자료(건축시공기술사 서브노트 PDF/이미지)를 분석하여 반드시 아래 JSON 형식으로만 응답하세요.
    {{
      "category": "반드시 다음 9개 중 정확히 1개 선택: {', '.join(STANDARD_CATEGORIES)}",
      "exam_type": "용어" 또는 "서술" (1교시 단답형이면 '용어', 2~4교시 논술형이면 '서술'),
      "sub_topic": "핵심 주제명 (파일명으로 쓰기 좋게 2~6단어로 간결하게, 예: 철근_피복두께, 캠버, 커튼월_누수방지)",
      "related_topics": "연계 기출 토픽 2~3개 (쉼표 구분)",
      "keywords": "핵심 키워드 3~5개 (쉼표 구분)",
      "key_points": "자료 내 정의, 특징, 원리, 수치, 기준(KCS), 원인, 대책, 도식 내용을 명사형·개조식으로 상세 추출"
    }}
    """
    response = call_gemini_with_retry(
        contents=[gemini_file, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1
        )
    )
    result = json.loads(response.text)
    if isinstance(result, list):
        result = result[0] if len(result) > 0 else {}
    if result.get("category") not in STANDARD_CATEGORIES:
        result["category"] = "01_총론_관리"
    if result.get("exam_type") not in ["용어", "서술"]:
        result["exam_type"] = "용어"
    result["filename"] = filename
    return result

def synthesize_and_merge_note(category: str, exam_type: str, sub_topic: str, existing_md: str, items: list) -> str:
    new_text = ""
    for i, item in enumerate(items, 1):
        new_text += (
            f"\n### [신규 자료 {i}: {item['filename']}]\n"
            f"- 연계 토픽: {item.get('related_topics', '')}\n"
            f"- 핵심 키워드: {item.get('keywords', '')}\n"
            f"- 추출 내용:\n{item.get('key_points', '')}\n"
        )

    length_guide = "1교시 단답형(용어 · 10점 · 1~1.2페이지 압축 분량)" if exam_type == "용어" else "2~4교시 논술형(서술 · 25점 · 3페이지 심화 분량)"

    system_instruction = f"""
    당신은 건축시공기술사 수석 합격자이자 채점위원 수준의 멘토입니다.
    [기존 마스터 노트]가 있다면 핵심 내용을 절대 삭제하지 말고, [신규 추가 자료]를 교차 분석해 통합·업그레이드하세요.

    [작성 분량 기준]
    - 유형: {length_guide}

    [필수 출력 구조 — 반드시 아래 출제 좌표 카드 + 5대 카테고리로 구분하여 작성]

    > **[연계 토픽]** (관련 기출 토픽 2~3개) | **[핵심 키워드]** (고득점 키워드·수치 3~5개)

    ## 1. 정의 (개요)
    - 핵심 개념, 목적, 출제 배경을 2~3줄로 명확히 요약 (명사형·개조식)

    ## 2. 특징 및 원리 (메커니즘)
    - 분류, 구성요소, 작용 원리, 핵심 수치·기준(KCS)을 표 또는 개조식으로 정리

    ## 3. 관련 도면 (SVG 시각화 및 설명)
    - 반드시 순수 SVG 태그(<svg> ... </svg>) 1개 이상 직접 작성 (서술형은 가능하면 2개)
    - 도면 바로 아래에 도면이 의미하는 핵심 메커니즘/시공 포인트를 2~4줄 개조식으로 설명
    - [절대 금지]: ASCII 아트(|, ─, ┌ 등), ```svg 또는 ``` 마크다운 코드 블록 감싸기 금지
    - <svg>와 </svg> 태그 내부에는 빈 줄(엔터 두 번) 절대 금지
    - viewBox="0 0 700 320" 기준, width="100%", 흰 배경(<rect width="100%" height="100%" fill="#ffffff"/>)
    - 미니멀 컬러: 검은색(#1f2937) 실선, 연한 회색(#f3f4f6) 채움, 포인트 블루(#2563eb) 치수선

    ## 4. 문제점 및 시공 시 유의사항
    - 원인 분석(4M: 재료·장비·시공법·관리) 및 단계별(설계·재료·시공·양생) 유의사항을 개조식으로 정리

    ## 5. 현장 제언 및 차별화 Kick
    - 최신 기준(KCS), 특수 수치, 스마트 건설·친환경 기술 적용, 현장 실무 사례 등 고득점 차별화 포인트 제시

    [문체 원칙]
    - 서술형 문장("~한다", "~해야 한다") 절대 금지. 명사형 종결, 개조식, 핵심 키워드·수치 중심 압축.
    """

    if existing_md:
        prompt = f"[주제]: {category} / {exam_type} / {sub_topic}\n\n[기존 마스터 노트]\n{existing_md}\n\n[신규 추가 자료]\n{new_text}\n\n기존 노트와 신규 자료를 통합해 위 5대 카테고리 구조로 업그레이드하세요."
    else:
        prompt = f"[주제]: {category} / {exam_type} / {sub_topic}\n\n[신규 자료]\n{new_text}\n\n위 5대 카테고리 구조에 맞춰 최초 마스터 노트를 작성하세요."

    response = call_gemini_with_retry(
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.2
        )
    )

    text = response.text
    text = re.sub(r"```(?:svg|html|xml)?\s*(<svg[\s\S]*?</svg>)\s*```", r"\1", text, flags=re.IGNORECASE)
    def clean_svg(match):
        svg_block = match.group(0)
        return "\n".join(line.strip() for line in svg_block.splitlines() if line.strip())
    text = re.sub(r"<svg[\s\S]*?</svg>", clean_svg, text, flags=re.IGNORECASE)
    return text

def render_answer_sheet(major: str, mid: str, minor: str, md_text: str, keyword: str = ""):
    header_html = f"""
    <table class="sheet-header-table">
        <tr>
            <td class="label">대분류</td>
            <td>{major}</td>
            <td class="label">유형</td>
            <td>{mid}</td>
            <td class="label">주제</td>
            <td><strong>{minor}</strong></td>
        </tr>
    </table>
    """
    st.markdown('<div class="answer-sheet">', unsafe_allow_html=True)
    st.markdown(header_html, unsafe_allow_html=True)

    parts = re.split(r"(<svg[\s\S]*?</svg>)", md_text, flags=re.IGNORECASE)
    for part in parts:
        if part.strip().lower().startswith("<svg"):
            svg_code = part.strip()
            st.markdown(f'<div class="svg-card">{svg_code}</div>', unsafe_allow_html=True)
        elif part.strip():
            text_part = part
            if keyword and keyword.strip():
                pattern = re.escape(keyword.strip())
                text_part = re.sub(
                    f"({pattern})",
                    r'<mark style="background-color:#fef08a; color:#111827; padding:0 3px; border-radius:3px;">\1</mark>',
                    text_part,
                    flags=re.IGNORECASE
                )
            st.markdown(text_part, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)

# ---------------- 메인 UI (캐시 1회 조회 후 4개 탭 공유) ----------------
saved_files = list_saved_notes_cached()
trash_files = list_trash_files_cached()
trash_count = len(trash_files)

tab_upload, tab_index, tab_vault, tab_trash = st.tabs([
    "자료 업로드",
    "전체 목차",
    "노트 보관함",
    f"휴지통 ({trash_count})" if trash_count else "휴지통"
])

# [탭 1] 업로드 및 누적 병합
with tab_upload:
    st.markdown("#### 서브노트 추가")
    st.caption("PDF, JPG, PNG 파일을 드래그 앤 드롭하면 아래 목록에 한 줄씩 추가됩니다. (대/중/소 3단계 자동 분류)")

    if "queued_files" not in st.session_state:
        st.session_state["queued_files"] = {}
    if "uploader_key" not in st.session_state:
        st.session_state["uploader_key"] = 0

    uploaded_files = st.file_uploader(
        "파일 업로드",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        label_visibility="collapsed",
        key=f"uploader_{st.session_state['uploader_key']}"
    )

    if uploaded_files:
        for f in uploaded_files:
            if f.name not in st.session_state["queued_files"]:
                st.session_state["queued_files"][f.name] = {
                    "name": f.name,
                    "size": f.size,
                    "data": f.getvalue(),
                }

    q_items = list(st.session_state["queued_files"].values())

    if q_items:
        st.markdown("---")
        c_info, c_all, c_none, c_del = st.columns([2.6, 1, 1, 1.2])
        with c_info:
            st.markdown(f"**업로드 대기 목록 ({len(q_items)}개)**")
        with c_all:
            if st.button("전체 체크", use_container_width=True):
                for item in q_items:
                    st.session_state[f"chk_{item['name']}"] = True
                st.rerun()
        with c_none:
            if st.button("전체 해제", use_container_width=True):
                for item in q_items:
                    st.session_state[f"chk_{item['name']}"] = False
                st.rerun()
        with c_del:
            if st.button("선택 삭제", type="secondary", use_container_width=True):
                to_delete = [
                    item["name"] for item in q_items
                    if st.session_state.get(f"chk_{item['name']}", False)
                ]
                for name in to_delete:
                    st.session_state["queued_files"].pop(name, None)
                    st.session_state.pop(f"chk_{name}", None)
                st.session_state["uploader_key"] += 1
                st.rerun()

        with st.container(height=760, border=True):
            for item in q_items:
                fname = item["name"]
                display_name = fname if len(fname) <= 70 else fname[:67] + "..."
                size_mb = f"{item['size'] / (1024 * 1024):.1f}MB" if item["size"] >= 1024 * 1024 else f"{item['size'] / 1024:.0f}KB"
                st.checkbox(
                    f"{display_name}  ({size_mb})",
                    key=f"chk_{fname}",
                    value=st.session_state.get(f"chk_{fname}", False)
                )

        st.markdown("")
        if st.button("분석 및 5대 카테고리 답안지 생성", type="primary"):
            grouped = {}
            progress_bar = st.progress(0)
            status_text = st.empty()

            for idx, item in enumerate(q_items):
                status_text.text(f"[{idx+1}/{len(q_items)}] {item['name']} 분석 및 분류 중")
                suffix = os.path.splitext(item["name"])[1]
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(item["data"])
                    tmp_path = tmp.name
                try:
                    g_file = client.files.upload(file=tmp_path)
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)

                analysis = analyze_and_classify(g_file, item["name"])
                cat = analysis["category"]
                exam_type = analysis["exam_type"]
                sub_topic = sanitize_filename(analysis.get("sub_topic", item["name"]))
                key = (cat, exam_type, sub_topic)
                grouped.setdefault(key, []).append(analysis)
                client.files.delete(name=g_file.name)
                progress_bar.progress((idx + 1) / len(q_items))

            for (cat, exam_type, sub_topic), items in grouped.items():
                path = f"{NOTES_FOLDER}/{cat}/{exam_type}/{sub_topic}.md"
                status_text.text(f"{path} 병합 및 저장 중")
                existing_md, sha = get_file_from_github(path)
                merged_md = synthesize_and_merge_note(cat, exam_type, sub_topic, existing_md, items)
                save_note_to_github(path, merged_md, sha, message=f"Merge {len(items)} files into {path}")
                st.success(f"{path} 저장 완료 ({len(items)}건 반영)")

            status_text.empty()
            st.session_state["queued_files"] = {}
            st.session_state["uploader_key"] += 1
            st.info("전체 목차 또는 노트 보관함 탭에서 실제 답안지 형태로 확인할 수 있습니다.")

# [탭 2] 전체 목차 (폴더 트리 + 대·중·소 클릭 시 Yes/No 팝업 이동)
with tab_index:
    st.markdown("#### 업로드 자료 전체 목차")
    st.caption("항목 앞의 화살표/박스를 눌러 접고 펼칠 수 있으며, 대·중·소 버튼을 클릭하면 이동 확인 팝업이 뜹니다.")

    if not saved_files:
        st.info("아직 저장된 노트가 없습니다. '자료 업로드' 탭에서 자료를 추가해 주세요.")
    else:
        tree = {}
        for f in saved_files:
            maj, mid, min_name = parse_level(f["path"])
            tree.setdefault(maj, {}).setdefault(mid, []).append((min_name, f["path"]))

        for maj in sorted(tree.keys()):
            mid_dict = tree[maj]
            maj_total = sum(len(v) for v in mid_dict.values())

            with st.expander(f"+ {maj}  ({maj_total}개)", expanded=False):
                if st.button(f"대분류 열기: {maj}", key=f"idx_maj_{maj}", type="secondary"):
                    confirm_move_dialog(maj, major=maj)

                for mid in sorted(mid_dict.keys()):
                    notes_in_mid = sorted(mid_dict[mid], key=lambda x: x[0])
                    st.markdown("<div style='margin-left: 18px; margin-top: 6px;'>", unsafe_allow_html=True)
                    with st.expander(f"+ {mid}  ({len(notes_in_mid)}개)", expanded=False):
                        if st.button(f"중분류 열기: {maj} / {mid}", key=f"idx_mid_{maj}_{mid}", type="secondary"):
                            confirm_move_dialog(f"{maj} / {mid}", major=maj, mid=mid)

                        for min_name, n_path in notes_in_mid:
                            if st.button(f"  - {min_name}", key=f"idx_min_{n_path}", use_container_width=True):
                                confirm_move_dialog(f"{maj} / {mid} / {min_name}", major=maj, mid=mid, note_path=n_path)
                    st.markdown("</div>", unsafe_allow_html=True)

# [탭 3] 노트 보관함 (대·중·소 계층 선택 및 일괄 삭제 + 실제 답안지 테두리)
with tab_vault:
    if not saved_files:
        st.info("저장된 노트가 없습니다. 자료 업로드 탭에서 문서를 추가해 주세요.")
    else:
        search_query = st.text_input(
            "키워드 검색",
            placeholder="공종명, 주제명 또는 본문 키워드 검색 (예: 균열, 캠버, 커튼월, KCS)",
            label_visibility="collapsed"
        ).strip()

        if search_query:
            q_lower = search_query.lower()
            filtered_files = [
                f for f in saved_files
                if q_lower in f["path"].lower() or q_lower in f["content"].lower()
            ]
        else:
            filtered_files = saved_files

        if not filtered_files:
            st.warning(f"'{search_query}' 키워드가 포함된 노트를 찾을 수 없습니다.")
        else:
            parsed = [(f, *parse_level(f["path"])) for f in filtered_files]
            col_list, col_content = st.columns([1.25, 3.1], gap="large")

            with col_list:
                majors = sorted(list({p[1] for p in parsed}))
                if st.session_state.get("sel_major") not in majors:
                    st.session_state["sel_major"] = majors[0]
                sel_major = st.selectbox("대분류 (공종)", majors, key="sel_major")

                mids = sorted(list({p[2] for p in parsed if p[1] == sel_major}))
                if st.session_state.get("sel_mid") not in mids:
                    st.session_state["sel_mid"] = mids[0]
                sel_mid = st.selectbox("중분류 (유형)", mids, key="sel_mid")

                major_files = [p[0] for p in parsed if p[1] == sel_major]
                mid_files = [p[0] for p in parsed if p[1] == sel_major and p[2] == sel_mid]

                dc_m1, dc_m2 = st.columns(2)
                with dc_m1:
                    if st.button("대분류 삭제", key="btn_del_major", use_container_width=True):
                        st.session_state["confirm_bulk_delete"] = ("major", sel_major, major_files)
                with dc_m2:
                    if st.button("중분류 삭제", key="btn_del_mid", use_container_width=True):
                        st.session_state["confirm_bulk_delete"] = ("mid", f"{sel_major}/{sel_mid}", mid_files)

                if st.session_state.get("confirm_bulk_delete"):
                    _, b_label, b_files = st.session_state["confirm_bulk_delete"]
                    st.warning(f"**'{b_label}'** 삭제 시 하위 노트 **{len(b_files)}개**가 휴지통(7일 보관)으로 이동합니다.")
                    bc1, bc2 = st.columns(2)
                    with bc1:
                        if st.button("휴지통 이동", type="primary", use_container_width=True):
                            move_to_trash(b_files, b_label)
                            st.session_state["confirm_bulk_delete"] = None
                            st.session_state["selected_note_path"] = None
                            st.toast(f"'{b_label}' ({len(b_files)}개) 휴지통으로 이동 완료")
                            st.rerun()
                    with bc2:
                        if st.button("취소", key="btn_cancel_bulk", use_container_width=True):
                            st.session_state["confirm_bulk_delete"] = None
                            st.rerun()

                st.markdown("<hr style='margin: 0.6rem 0;'>", unsafe_allow_html=True)
                st.markdown(f'<div class="sidebar-label">소분류 ({len(mid_files)})</div>', unsafe_allow_html=True)

                mid_paths = [f["path"] for f in mid_files]
                if "selected_note_path" not in st.session_state or st.session_state["selected_note_path"] not in mid_paths:
                    st.session_state["selected_note_path"] = mid_paths[0]
                if "edit_mode" not in st.session_state:
                    st.session_state["edit_mode"] = False

                for f in mid_files:
                    minor_name = f["name"].replace(".md", "")
                    is_selected = (st.session_state["selected_note_path"] == f["path"])
                    if st.button(
                        minor_name,
                        key=f"note_btn_{f['path']}",
                        type="primary" if is_selected else "secondary",
                        use_container_width=True
                    ):
                        st.session_state["selected_note_path"] = f["path"]
                        st.session_state["edit_mode"] = False
                        st.session_state["confirm_delete_file"] = None
                        st.rerun()

            with col_content:
                selected_path = st.session_state["selected_note_path"]
                target_file = next(f for f in mid_files if f["path"] == selected_path)
                major_lbl, mid_lbl, minor_lbl = parse_level(target_file["path"])
                current_content = target_file["content"]

                top_c1, top_c2, top_c3 = st.columns([3.0, 0.9, 0.9])
                with top_c1:
                    st.markdown(f"#### {minor_lbl}")
                with top_c2:
                    if not st.session_state["edit_mode"]:
                        if st.button("편집", type="secondary", use_container_width=True):
                            st.session_state["edit_mode"] = True
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()
                    else:
                        if st.button("답안지 보기", type="secondary", use_container_width=True):
                            st.session_state["edit_mode"] = False
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()
                with top_c3:
                    if st.button("소분류 삭제", key="btn_del_minor_top", use_container_width=True):
                        st.session_state["confirm_delete_file"] = selected_path

                if st.session_state.get("confirm_delete_file") == selected_path:
                    st.warning(f"'{minor_lbl}' 노트를 휴지통(7일 보관)으로 이동하시겠습니까?")
                    dc1, dc2 = st.columns(2)
                    with dc1:
                        if st.button("삭제 확인", type="primary", use_container_width=True):
                            move_to_trash([target_file], minor_lbl)
                            st.session_state["confirm_delete_file"] = None
                            st.session_state["selected_note_path"] = None
                            st.session_state["edit_mode"] = False
                            st.toast(f"'{minor_lbl}' 휴지통으로 이동 완료")
                            st.rerun()
                    with dc2:
                        if st.button("취소", key="btn_cancel_minor", use_container_width=True):
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()

                if not st.session_state["edit_mode"]:
                    render_answer_sheet(major_lbl, mid_lbl, minor_lbl, current_content, keyword=search_query)
                else:
                    edited_content = st.text_area(
                        "마크다운 편집",
                        value=current_content,
                        height=560,
                        label_visibility="collapsed"
                    )
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        if st.button("저장", type="primary", use_container_width=True):
                            save_note_to_github(
                                target_file["path"],
                                edited_content,
                                target_file["sha"],
                                message=f"Manual edit: {selected_path}"
                            )
                            st.session_state["edit_mode"] = False
                            st.toast("변경 사항이 저장되었습니다.")
                            st.rerun()
                    with ec2:
                        st.download_button(
                            label="다운로드 (.md)",
                            data=edited_content.encode("utf-8"),
                            file_name=target_file["name"],
                            mime="text/markdown",
                            use_container_width=True
                        )

# [탭 4] 휴지통 (7일 보관 · 자동 영구 삭제 · 원클릭 복구)
with tab_trash:
    st.markdown("#### 휴지통 (삭제 후 7일 보관 · 경과 시 자동 영구 삭제)")

    if not trash_files:
        st.info("휴지통이 비어 있습니다.")
    else:
        hc1, hc2 = st.columns([4, 1])
        with hc1:
            st.caption(f"현재 보관 중인 삭제 노트: {len(trash_files)}개")
        with hc2:
            if st.button("휴지통 비우기", type="secondary", use_container_width=True):
                for tf in trash_files:
                    repo.delete_file(tf["path"], f"Empty trash: {tf['name']}", tf["sha"])
                clear_github_cache()
                st.toast("휴지통을 모두 비웠습니다.")
                st.rerun()

        st.markdown("---")
        now = datetime.now()
        for tf in trash_files:
            del_date, orig_path = decode_trash_info(tf["name"])
            orig_rel = orig_path.replace(f"{NOTES_FOLDER}/", "")
            if del_date:
                days_left = max(0, TRASH_RETENTION_DAYS - (now - del_date).days)
                meta_txt = f"삭제일: {del_date.strftime('%Y-%m-%d')}  |  자동 삭제까지 **D-{days_left}**"
            else:
                meta_txt = "삭제일 정보 없음"

            tc1, tc2, tc3 = st.columns([3.8, 0.8, 0.9])
            with tc1:
                st.markdown(f"**{orig_rel}**  \n<span style='color:#6b7280; font-size:0.84rem;'>{meta_txt}</span>", unsafe_allow_html=True)
            with tc2:
                if st.button("복구", key=f"restore_{tf['name']}", type="primary", use_container_width=True):
                    restored = restore_from_trash(tf)
                    st.toast(f"복구 완료: {restored}")
                    st.rerun()
            with tc3:
                if st.button("영구 삭제", key=f"purge_{tf['name']}", type="secondary", use_container_width=True):
                    repo.delete_file(tf["path"], f"Permanent delete: {tf['name']}", tf["sha"])
                    clear_github_cache()
                    st.toast(f"영구 삭제 완료: {orig_rel}")
                    st.rerun()
            st.markdown("<hr style='margin: 0.4rem 0; border-top: 1px solid #f1f5f9;'>", unsafe_allow_html=True)
