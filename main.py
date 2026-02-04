import streamlit as st
import pyttsx3
import tempfile
import os
import base64
import asyncio
import edge_tts   # pip install edge-tts


# ---------- TTS helper functions ----------

def pyttsx3_to_bytes(text, rate=175, volume=0.9, voice_id=None, ext="mp3"):
    """
    Local/offline TTS using system voices via pyttsx3.

    save_to_file() needs a real filename, so we write to a temp file
    then read it back into memory.
    """
    engine = pyttsx3.init()
    engine.setProperty("rate", rate)
    engine.setProperty("volume", volume)
    if voice_id is not None:
        engine.setProperty("voice", voice_id)

    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as tmp:
        tmp_name = tmp.name

    engine.save_to_file(text, tmp_name)
    engine.runAndWait()

    with open(tmp_name, "rb") as f:
        audio_bytes = f.read()
    os.remove(tmp_name)

    return audio_bytes


async def _edge_tts_save_async(text, voice, filepath):
    """
    Async Edge‑TTS call to save MP3.

    Edge‑TTS exposes Microsoft’s cloud neural voices, e.g.
    'en-US-JennyNeural', 'en-US-GuyNeural'.
    """
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(filepath)


def edge_tts_to_bytes(text, voice="en-US-JennyNeural", ext="mp3"):
    """
    Blocking wrapper around Edge‑TTS that returns audio bytes.

    The default Edge‑TTS format is a standard MP3 stream that mobile
    browsers can play when labeled with MIME type audio/mpeg.
    """
    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as tmp:
        tmp_name = tmp.name

    asyncio.run(_edge_tts_save_async(text, voice, tmp_name))

    with open(tmp_name, "rb") as f:
        audio_bytes = f.read()
    os.remove(tmp_name)

    return audio_bytes


def get_download_link(audio_bytes, filename="speech.mp3", mime="audio/mpeg"):
    """(Optional) Create an HTML download link for the generated audio."""
    b64 = base64.b64encode(audio_bytes).decode()
    href = f'<a href="data:{mime};base64,{b64}" download="{filename}">📥 Download MP3</a>'
    return href


# ---------- Streamlit app ----------

st.set_page_config(page_title="Text to Speech", layout="centered")
st.title("🎙️ Text to Speech Converter")
st.markdown("Paste your text below and convert it to speech.")

# Initialise session state for text area so Clear works.
if "text_to_convert" not in st.session_state:
    st.session_state["text_to_convert"] = ""

# Sidebar: engine + settings
with st.sidebar:
    st.header("⚙️ Settings")

    engine_choice = st.radio(
        "Engine",
        ["Neural (better, online)", "Local (offline)"],
        index=0,
        help="Neural uses Edge‑TTS online voices; Local uses system voices via pyttsx3.",
    )

    rate = st.slider("Speech Speed", 100, 300, 175)
    volume = st.slider("Volume", 0.0, 1.0, 0.9)

    if engine_choice.startswith("Local"):
        # Use pyttsx3 to list system voices
        tmp_engine = pyttsx3.init()
        voices = tmp_engine.getProperty("voices")
        voice_labels = [f"{i}: {v.name}" for i, v in enumerate(voices)]
        voice_index = st.selectbox(
            "Local voice",
            range(len(voices)),
            format_func=lambda i: voice_labels[i],
        )
        selected_local_voice_id = voices[voice_index].id
        selected_neural_voice = None
    else:
        # Curated set of high‑quality neural voices.
        neural_voices = {
            "Jenny (US Female)": "en-US-JennyNeural",
            "Guy (US Male)": "en-US-GuyNeural",
            "Aria (US Female)": "en-US-AriaNeural",
            "Emma (UK Female)": "en-GB-EmmaNeural",
            "Ryan (UK Male)": "en-GB-RyanNeural",
        }
        label = st.selectbox("Neural voice", list(neural_voices.keys()))
        selected_neural_voice = neural_voices[label]
        selected_local_voice_id = None


# Clear callback
def clear_text():
    st.session_state["text_to_convert"] = ""


# Main text area bound to session_state
text = st.text_area(
    "Enter text to convert",
    height=300,
    placeholder="Paste your text here...",
    key="text_to_convert",
)

col1, col2 = st.columns([3, 1])
with col1:
    convert_btn = st.button("🎬 Convert to Speech", use_container_width=True)
with col2:
    st.button("🗑️ Clear", on_click=clear_text, use_container_width=True)


if convert_btn and text.strip():
    with st.spinner("Generating audio..."):
        try:
            if engine_choice.startswith("Local"):
                audio_bytes = pyttsx3_to_bytes(
                    text,
                    rate=rate,
                    volume=volume,
                    voice_id=selected_local_voice_id,
                    ext="mp3",
                )
            else:
                audio_bytes = edge_tts_to_bytes(
                    text,
                    voice=selected_neural_voice,
                    ext="mp3",
                )

            # Use standard MIME "audio/mpeg" so iOS Safari/Brave can play it.
            st.audio(audio_bytes, format="audio/mpeg")

            # Mobile‑friendly download button
            st.download_button(
                label="📥 Download MP3",
                data=audio_bytes,
                file_name="speech.mp3",
                mime="audio/mpeg",
            )

            # (Optional) keep the HTML link as an alternative
            # st.markdown(
            #     get_download_link(audio_bytes, filename="speech.mp3"),
            #     unsafe_allow_html=True,
            # )

            st.caption(f"File size: {len(audio_bytes) / 1024:.1f} KB")
        except Exception as e:
            st.error(f"Error while generating audio: {e}")

elif convert_btn and not text.strip():
    st.warning("Please paste some text before converting.")
