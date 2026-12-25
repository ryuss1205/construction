import os
import re
import json
import time
import tempfile
import streamlit as st
from github import Github, GithubException
from google import genai
from google.genai import types

st.set_page_config(
    page_title="시공기술사 노트 아카이브",
    layout="wide",
    initial_sidebar_state="auto"
)

# ---------------- 모던 & 미니멀 커스텀 CSS ----------------
st.markdown(
    """
    <style>
    /* 전체 배경 및 폰트 여백 정돈 */
    .block-container {
        padding-top: 2.2rem;
        padding-bottom: 3rem;
        max-width: 1280px;
    }

    /* 타이포그래피 */
    h1 {
        font-weight: 700 !important;
        letter-spacing: -0.03em !important;
        font-size: 1.85rem !important;
        color: #111827 !important;
        margin-bottom: 0.25rem !important;
    }
    h2, h3, h4 {
        font-weight: 600 !important;
        letter-spacing: -0.02em !important;
        color: #1f2937 !important;
    }

    /* 서브타이틀 */
    .app-subtitle {
        color: #6b7280;
        font-size: 0.92rem;
        margin-bottom: 1.6rem;
    }

    /* 탭 스타일 (미니멀 언더라인) */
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

    /* 파일 업로드(드래그 앤 드롭) 영역 확대 & 모던화 */
    [data-testid="stFileUploaderDropzone"] {
        min-height: 240px;
        padding: 40px 24px;
        border: 1.5px dashed #cbd5e1;
        border-radius: 12px;
        background-color: #f8fafc;
        transition: all 0.15s ease;
    }
    [data-testid="stFileUploaderDropzone"]:hover {
        background-color: #f1f5f9;
        border-color: #334155;
    }

    /* 업로드된 파일 목록 5줄 이상 한눈에 보이도록 확대 */
    [data-testid="stFileUploader"] section + div {
        max-height: 450px !important;
        overflow-y: auto !important;
    }
    [data-testid="stFileUploader"] ul {
        max-height: 320px !important;
        overflow-y: auto !important;
    }

    /* 버튼 모던화 */
    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 500;
        font-size: 0.88rem;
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

    /* 미리보기 카드 컨테이너 */
    .preview-surface {
        background-color: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 12px;
        padding: 24px 28px;
        margin-top: 0.5rem;
    }

    /* 목록 구분 헤더 */
    .sidebar-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #6b7280;
        margin-bottom: 0.6rem;
    }

    /* SVG 도면 카드 */
    .svg-card {
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 10px;
        padding: 18px;
        margin: 14px 0;
        text-align: center;
        overflow-x: auto;
    }
    </style>
    """,
    unsafe_allow_html=True
)

st.markdown("# 시공기술사 마스터 노트")
st.markdown('<div class="app-subtitle">서브노트 자동 분류 · 핵심/차별화 병합 · 영구 아카이브</div>', unsafe_allow_html=True)

# ---------------- 사이드바 로그인 ----------------
with st.sidebar:
    st.markdown('<div class="sidebar-label">Access</div>', unsafe_allow_html=True)
    user_pw = st.text_input("비밀번호", type="password", placeholder="비밀번호 입력", label_visibility="collapsed")
    st.markdown("---")
    st.markdown(
        "**사용 안내**\n"
        "- **자료 업로드:** PDF/이미지 분석 후 공종별 노트에 누적 병합\n"
        "- **노트 보관함:** 좌측 목록에서 항목 선택 후 열람 및 편집"
    )

correct_pw = st.secrets.get("APP_PASSWORD", "")
if not correct_pw or user_pw != correct_pw:
    st.info("좌측 사이드바에 비밀번호를 입력해 주세요.")
    st.stop()

# API 및 GitHub 연결
client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
gh = Github(st.secrets["GITHUB_TOKEN"])
repo = gh.get_repo(st.secrets["GITHUB_REPO"])
NOTES_FOLDER = "master_notes"

# ---------------- 헬퍼 함수 ----------------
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

def upload_to_gemini(uploaded_file):
    suffix = os.path.splitext(uploaded_file.name)[1]
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(uploaded_file.getvalue())
        tmp_path = tmp.name
    try:
        return client.files.upload(file=tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

def analyze_and_classify(gemini_file, filename: str) -> dict:
    prompt = """
    이 자료(시공기술사 서브노트 PDF/이미지)를 분석하여 반드시 아래 JSON 형식으로만 응답하세요.
    {
      "category": "대분류 공종 (예: 토공사, 기초공사, 철근콘크리트공사, 철골공사, 방수공사, 마감공사, 가설공정품질 중 택1)",
      "sub_topic": "세부 핵심 주제명",
      "key_points": "자료 내 핵심 키워드, 수치, 기준(KCS), 원인, 대책, 도식 내용을 명사형·개조식으로 상세 추출"
    }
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
    result["filename"] = filename
    return result

def get_existing_note(category: str):
    safe_name = category.replace("/", "_").replace(" ", "")
    path = f"{NOTES_FOLDER}/{safe_name}.md"
    try:
        file_content = repo.get_contents(path)
        return file_content.decoded_content.decode("utf-8"), file_content.sha, path
    except GithubException:
        return "", None, path

def save_note_to_github(path: str, content: str, sha: str = None, message: str = "Update master note"):
    if sha:
        repo.update_file(path, message, content, sha)
    else:
        repo.create_file(path, message, content)

def delete_note_from_github(path: str, sha: str, message: str = "Delete master note"):
    repo.delete_file(path, message, sha)

def list_saved_notes():
    try:
        contents = repo.get_contents(NOTES_FOLDER)
        return sorted([c for c in contents if c.name.endswith(".md")], key=lambda x: x.name)
    except GithubException:
        return []

def synthesize_and_merge_note(category: str, existing_md: str, items: list) -> str:
    new_text = ""
    for i, item in enumerate(items, 1):
        new_text += f"\n### [신규 자료 {i}: {item['filename']} | 세부주제: {item['sub_topic']}]\n{item['key_points']}\n"

    system_instruction = """
    당신은 건축시공기술사 수석 합격자이자 채점위원 수준의 멘토입니다.
    [기존 마스터 노트]가 있다면 핵심 내용을 삭제하지 말고, [신규 추가 자료]를 교차 분석해 통합·업그레이드하세요.

    [작성 원칙]
    1. 문체: 서술형 금지. 명사형 종결, 개조식, 핵심 키워드·수치 중심 압축.
    2. 융합 전략:
       - [빈출·공통 핵심]: 여러 자료에서 반복 등장하는 필수 이론, 메커니즘, 원인/대책.
       - [차별화 Kick]: 소수 자료에만 있으나 고득점을 가르는 최신 기준(KCS), 특수 수치, 현장 사례.
    3. 구조: 기술사 표준 목차 준수 (개요 → 분류/원리/메커니즘 → 문제점/원인 → 대책/시공 유의사항 → 결론/현장 제언).
    4. 시각화 (절대 ASCII 아트 및 코드블록 금지):
       - 텍스트 기호(|, ─, ┌ 등)를 절대 사용하지 마세요.
       - 반드시 순수 SVG 태그(<svg> ... </svg>)만 본문에 직접 작성하세요.
       - ```svg 또는 ``` 같은 마크다운 코드 블록 기호를 절대 감싸지 마세요.
       - <svg>와 </svg> 태그 내부에는 빈 줄(엔터 두 번)을 절대 넣지 마세요.
       - viewBox="0 0 700 320" 기준, width="100%", 흰 배경(<rect width="100%" height="100%" fill="#ffffff"/>).
       - 미니멀 컬러: 검은색(#1f2937) 실선, 연한 회색(#f3f4f6) 채움, 포인트 블루(#2563eb) 치수선.
    """

    if existing_md:
        prompt = f"[카테고리]: {category}\n\n[기존 마스터 노트]\n{existing_md}\n\n[신규 추가 자료]\n{new_text}\n\n기존 노트와 신규 자료를 통합해 더 완성도 높은 마스터 노트로 업데이트하세요."
    else:
        prompt = f"[카테고리]: {category}\n\n[신규 자료]\n{new_text}\n\n이 카테고리의 최초 마스터 노트를 작성하세요."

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

# [탭 2] 보관함 (키워드 검색 + 좌측 목록 / 우측 미리보기 + 상단 편집 버튼)
tab_upload, tab_vault = st.tabs(["자료 업로드", "노트 보관함"])
with tab_vault:
    saved_files = list_saved_notes()

    if not saved_files:
        st.info("저장된 노트가 없습니다. 자료 업로드 탭에서 문서를 추가해 주세요.")
    else:
        # 키워드 검색창
        search_query = st.text_input(
            "키워드 검색",
            placeholder="파일명 또는 본문 키워드 검색 (예: 균열, 방음벽, KCS)",
            label_visibility="collapsed"
        ).strip()

        # 파일명 + 본문 내용 기준 필터링
        if search_query:
            filtered_files = []
            q_lower = search_query.lower()
            for f in saved_files:
                fname_match = q_lower in f.name.lower()
                content_match = q_lower in f.decoded_content.decode("utf-8").lower()
                if fname_match or content_match:
                    filtered_files.append(f)
        else:
            filtered_files = saved_files

        if not filtered_files:
            st.warning(f"'{search_query}' 키워드가 포함된 노트를 찾을 수 없습니다.")
        else:
            file_names = [f.name for f in filtered_files]

            if "selected_note" not in st.session_state or st.session_state["selected_note"] not in file_names:
                st.session_state["selected_note"] = file_names[0]
            if "edit_mode" not in st.session_state:
                st.session_state["edit_mode"] = False

            col_list, col_content = st.columns([1, 3.2], gap="large")

            # 좌측: 노트 목록
            with col_list:
                label_text = f"Search ({len(file_names)})" if search_query else f"Notes ({len(file_names)})"
                st.markdown(f'<div class="sidebar-label">{label_text}</div>', unsafe_allow_html=True)
                for fname in file_names:
                    is_selected = (st.session_state["selected_note"] == fname)
                    label = fname.replace(".md", "")
                    if st.button(
                        label,
                        key=f"note_btn_{fname}",
                        type="primary" if is_selected else "secondary",
                        use_container_width=True
                    ):
                        st.session_state["selected_note"] = fname
                        st.session_state["edit_mode"] = False
                        st.session_state["confirm_delete_file"] = None
                        st.rerun()

            # 우측: 미리보기 또는 직접 편집
            with col_content:
                selected_name = st.session_state["selected_note"]
                target_file = next(f for f in filtered_files if f.name == selected_name)
                current_content = target_file.decoded_content.decode("utf-8")

                # 상단 헤더 바 (제목 + 우측 편집/미리보기 전환 버튼)
                header_col, action_col = st.columns([3.5, 1])
                with header_col:
                    st.markdown(f"### {selected_name.replace('.md', '')}")
                with action_col:
                    st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
                    if not st.session_state["edit_mode"]:
                        if st.button("편집", type="secondary", use_container_width=True):
                            st.session_state["edit_mode"] = True
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()
                    else:
                        if st.button("미리보기", type="secondary", use_container_width=True):
                            st.session_state["edit_mode"] = False
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()

                st.markdown("<hr style='margin: 0.4rem 0 1.2rem 0; border: none; border-top: 1px solid #e5e7eb;'>", unsafe_allow_html=True)

                # [보기 모드] (검색어 하이라이트 적용)
                if not st.session_state["edit_mode"]:
                    render_markdown_with_svg(current_content, keyword=search_query)

                # [직접 편집 모드]
                else:
                    edited_content = st.text_area(
                        "마크다운 편집",
                        value=current_content,
                        height=520,
                        label_visibility="collapsed"
                    )
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        if st.button("저장", type="primary", use_container_width=True):
                            save_note_to_github(
                                target_file.path,
                                edited_content,
                                target_file.sha,
                                message=f"Manual edit: {selected_name}"
                            )
                            st.session_state["edit_mode"] = False
                            st.toast("변경 사항이 저장되었습니다.")
                            st.rerun()
                    with c2:
                        st.download_button(
                            label="다운로드 (.md)",
                            data=edited_content.encode("utf-8"),
                            file_name=selected_name,
                            mime="text/markdown",
                            use_container_width=True
                        )
                    with c3:
                        if st.button("삭제", use_container_width=True):
                            st.session_state["confirm_delete_file"] = selected_name

                    if st.session_state.get("confirm_delete_file") == selected_name:
                        st.warning(f"'{selected_name}' 파일을 정말 삭제하시겠습니까? GitHub에서도 함께 삭제됩니다.")
                        dc1, dc2 = st.columns(2)
                        with dc1:
                            if st.button("삭제 확인", type="primary", use_container_width=True):
                                delete_note_from_github(
                                    target_file.path,
                                    target_file.sha,
                                    message=f"Delete note: {selected_name}"
                                )
                                st.session_state["confirm_delete_file"] = None
                                st.session_state["selected_note"] = None
                                st.session_state["edit_mode"] = False
                                st.toast(f"'{selected_name}' 삭제 완료")
                                st.rerun()
                        with dc2:
                            if st.button("취소", use_container_width=True):
                                st.session_state["confirm_delete_file"] = None
                                st.rerun()

# ---------------- 메인 UI (2개 탭) ----------------
tab_upload, tab_vault = st.tabs(["자료 업로드", "노트 보관함"])

# [탭 1] 업로드 및 누적 병합
with tab_upload:
    st.markdown("#### 서브노트 추가")
    st.caption("PDF, JPG, PNG 파일을 아래 영역에 드래그 앤 드롭한 뒤 병합을 실행하세요.")

    uploaded_files = st.file_uploader(
        "파일 업로드",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        label_visibility="collapsed"
    )

    if uploaded_files:
        st.markdown("")
        if st.button("분석 및 기존 노트에 병합", type="primary"):
            categories = {}
            progress_bar = st.progress(0)
            status_text = st.empty()

            for idx, file in enumerate(uploaded_files):
                status_text.text(f"[{idx+1}/{len(uploaded_files)}] {file.name} 분석 중")
                g_file = upload_to_gemini(file)
                analysis = analyze_and_classify(g_file, file.name)
                cat = analysis.get("category", "기타_미분류")
                categories.setdefault(cat, []).append(analysis)
                client.files.delete(name=g_file.name)
                progress_bar.progress((idx + 1) / len(uploaded_files))

            for cat, items in categories.items():
                status_text.text(f"{cat} 노트 병합 및 저장 중")
                existing_md, sha, path = get_existing_note(cat)
                merged_md = synthesize_and_merge_note(cat, existing_md, items)
                save_note_to_github(path, merged_md, sha, message=f"Merge {len(items)} files into {cat}")
                st.success(f"{path} 저장 완료 ({len(items)}건 반영)")

            status_text.empty()
            st.info("노트 보관함 탭에서 업데이트된 문서를 확인할 수 있습니다.")

# [탭 2] 보관함 (좌측 목록 / 우측 미리보기 + 상단 편집 버튼)
with tab_vault:
    saved_files = list_saved_notes()

    if not saved_files:
        st.info("저장된 노트가 없습니다. 자료 업로드 탭에서 문서를 추가해 주세요.")
    else:
        file_names = [f.name for f in saved_files]

        if "selected_note" not in st.session_state or st.session_state["selected_note"] not in file_names:
            st.session_state["selected_note"] = file_names[0]
        if "edit_mode" not in st.session_state:
            st.session_state["edit_mode"] = False

        col_list, col_content = st.columns([1, 3.2], gap="large")

        # 좌측: 노트 목록
        with col_list:
            st.markdown(f'<div class="sidebar-label">Notes ({len(file_names)})</div>', unsafe_allow_html=True)
            for fname in file_names:
                is_selected = (st.session_state["selected_note"] == fname)
                label = fname.replace(".md", "")
                if st.button(
                    label,
                    key=f"note_btn_{fname}",
                    type="primary" if is_selected else "secondary",
                    use_container_width=True
                ):
                    st.session_state["selected_note"] = fname
                    st.session_state["edit_mode"] = False
                    st.session_state["confirm_delete_file"] = None
                    st.rerun()

        # 우측: 미리보기 또는 직접 편집
        with col_content:
            selected_name = st.session_state["selected_note"]
            target_file = next(f for f in saved_files if f.name == selected_name)
            current_content = target_file.decoded_content.decode("utf-8")

            # 상단 헤더 바 (제목 + 우측 편집/미리보기 전환 버튼)
            header_col, action_col = st.columns([3.5, 1])
            with header_col:
                st.markdown(f"### {selected_name.replace('.md', '')}")
            with action_col:
                st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
                if not st.session_state["edit_mode"]:
                    if st.button("편집", type="secondary", use_container_width=True):
                        st.session_state["edit_mode"] = True
                        st.session_state["confirm_delete_file"] = None
                        st.rerun()
                else:
                    if st.button("미리보기", type="secondary", use_container_width=True):
                        st.session_state["edit_mode"] = False
                        st.session_state["confirm_delete_file"] = None
                        st.rerun()

            st.markdown("<hr style='margin: 0.4rem 0 1.2rem 0; border: none; border-top: 1px solid #e5e7eb;'>", unsafe_allow_html=True)

            # [보기 모드]
            if not st.session_state["edit_mode"]:
                render_markdown_with_svg(current_content)

            # [직접 편집 모드]
            else:
                edited_content = st.text_area(
                    "마크다운 편집",
                    value=current_content,
                    height=520,
                    label_visibility="collapsed"
                )
                c1, c2, c3 = st.columns(3)
                with c1:
                    if st.button("저장", type="primary", use_container_width=True):
                        save_note_to_github(
                            target_file.path,
                            edited_content,
                            target_file.sha,
                            message=f"Manual edit: {selected_name}"
                        )
                        st.session_state["edit_mode"] = False
                        st.toast("변경 사항이 저장되었습니다.")
                        st.rerun()
                with c2:
                    st.download_button(
                        label="다운로드 (.md)",
                        data=edited_content.encode("utf-8"),
                        file_name=selected_name,
                        mime="text/markdown",
                        use_container_width=True
                    )
                with c3:
                    if st.button("삭제", use_container_width=True):
                        st.session_state["confirm_delete_file"] = selected_name

                if st.session_state.get("confirm_delete_file") == selected_name:
                    st.warning(f"'{selected_name}' 파일을 정말 삭제하시겠습니까? GitHub에서도 함께 삭제됩니다.")
                    dc1, dc2 = st.columns(2)
                    with dc1:
                        if st.button("삭제 확인", type="primary", use_container_width=True):
                            delete_note_from_github(
                                target_file.path,
                                target_file.sha,
                                message=f"Delete note: {selected_name}"
                            )
                            st.session_state["confirm_delete_file"] = None
                            st.session_state["selected_note"] = None
                            st.session_state["edit_mode"] = False
                            st.toast(f"'{selected_name}' 삭제 완료")
                            st.rerun()
                    with dc2:
                        if st.button("취소", use_container_width=True):
                            st.session_state["confirm_delete_file"] = None
                            st.rerun()
