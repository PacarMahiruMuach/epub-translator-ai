import os
from flask import Flask, request, jsonify, render_template
from bs4 import BeautifulSoup
import zipfile
from dotenv import load_dotenv

# Import kedua library AI
import google.generativeai as genai
from groq import Groq

# Load konfigurasi dari file .env
load_dotenv()

# Konfigurasi Gemini API
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)

# Konfigurasi Groq API
groq_key = os.environ.get("GROQ_API_KEY")
if groq_key:
    groq_client = Groq(api_key=groq_key)

app = Flask(__name__)

# Untuk menyimpan isi buku agar bisa dibaca oleh Chatbot RAG
CURRENT_BOOK_TEXT = ""

def extract_text_from_epub(epub_path):
    chapters = []
    try:
        with zipfile.ZipFile(epub_path, 'r') as archive:
            file_list = sorted(archive.namelist())
            for item in file_list:
                if item.endswith(('.html', '.htm', '.xhtml')):
                    try:
                        content = archive.read(item)
                        soup = BeautifulSoup(content, 'html.parser')
                        body = soup.find('body')
                        text = body.get_text(separator='\n') if body else soup.get_text(separator='\n')
                        cleaned_text = text.strip()
                        if cleaned_text:
                            chapters.append(cleaned_text)
                    except:
                        continue
        if not chapters:
            return "Teks tidak ditemukan."
        return '\n\n'.join(chapters)
    except:
        raise Exception("File rusak atau bukan format EPUB yang valid.")

def get_active_gemini_model():
    """Fungsi pembantu untuk mencari model Gemini yang aktif."""
    for m in genai.list_models():
        if 'generateContent' in m.supported_generation_methods:
            if 'flash' in m.name.lower(): 
                return m.name
    return None

@app.route('/')
def index():
    return render_template('index.html')

# ROUTE 1: UNTUK MENERJEMAHKAN BUKU
@app.route('/process', methods=['POST'])
def process_epub():
    global CURRENT_BOOK_TEXT
    
    if 'file' not in request.files:
        return jsonify({'error': 'Tidak ada file yang diunggah'}), 400
    
    file = request.files['file']
    target_lang = request.form.get('target_language', 'id') 
    
    # Menangkap pilihan model dari HTML (default menggunakan gemini jika tidak ada)
    model_choice = request.form.get('model_choice', 'gemini')
    
    if file and file.filename.endswith('.epub'):
        filepath = 'temp_book.epub'
        file.save(filepath)
        
        try:
            extracted_text = extract_text_from_epub(filepath)
            if os.path.exists(filepath):
                os.remove(filepath)
            
            # SIMPAN KE MEMORI UNTUK CHATBOT (RAG)
            CURRENT_BOOK_TEXT = extracted_text
            
            # Potong teks untuk preview & terjemahan agar cepat
            text_to_translate = extracted_text[:2000]
            preview_arabic = text_to_translate + "\n\n... "
            
            # Peta Bahasa untuk Prompt
            bahasa_map = {
                'id': 'Bahasa Indonesia', 'jv': 'Bahasa Jawa', 'su': 'Bahasa Sunda',
                'ms': 'Bahasa Melayu', 'tl': 'Bahasa Tagalog', 'vi': 'Bahasa Vietnam',
                'th': 'Bahasa Thailand', 'en': 'Bahasa Inggris', 'ar': 'Bahasa Arab',
                'ja': 'Bahasa Jepang', 'ko': 'Bahasa Korea', 'zh': 'Bahasa Mandarin',
                'hi': 'Bahasa Hindi', 'bn': 'Bahasa Bengali', 'ur': 'Bahasa Urdu',
                'fa': 'Bahasa Persia', 'es': 'Bahasa Spanyol', 'fr': 'Bahasa Prancis',
                'de': 'Bahasa Jerman', 'it': 'Bahasa Italia', 'pt': 'Bahasa Portugis',
                'nl': 'Bahasa Belanda', 'ru': 'Bahasa Rusia', 'uk': 'Bahasa Ukraina',
                'pl': 'Bahasa Polandia', 'el': 'Bahasa Yunani', 'sv': 'Bahasa Swedia',
                'tr': 'Bahasa Turki', 'he': 'Bahasa Ibrani', 'sw': 'Bahasa Swahili'
            }
            nama_bahasa = bahasa_map.get(target_lang, 'Bahasa Indonesia')
           
            translated_text = ""
            
            # Mendefinisikan prompt
            prompt = (
                f"Terjemahkan teks bahasa Arab berikut ke dalam {nama_bahasa} secara akurat. "
                f"Gunakan format Markdown untuk menstrukturkan teks agar enak dibaca: "
                f"Gunakan '#' untuk judul buku, '##' atau '###' untuk judul bab/kategori/nama menu, "
                f"dan ketebalan '**' untuk label penting (seperti Nama, Penulis, dll). "
                f"Hanya berikan hasil terjemahan berformat markdown tanpa penjelasan pembuka atau penutup tambahan:\n\n{text_to_translate}"
            )
            
            # LOGIKA PEMILIHAN MODEL AI
            if model_choice == 'gemini':
                if gemini_key:
                    nama_model_aktif = get_active_gemini_model()
                    if not nama_model_aktif:
                        translated_text = "Error: Tidak ada model Gemini yang tersedia."
                    else:
                        try:
                            model = genai.GenerativeModel(nama_model_aktif) 
                            response = model.generate_content(prompt)
                            translated_text = response.text
                        except ValueError:
                            translated_text = (
                                "⚠️ **PROSES DIBLOKIR OLEH GOOGLE GEMINI**\n\n"
                                "Gemini menolak menerjemahkan bagian ini karena sistem keamanan mendeteksi "
                                "teks ini sebagai materi yang dilindungi hak cipta."
                            )
                        except Exception as e:
                            translated_text = f"⚠️ Error dari Gemini: {str(e)}"
                else:
                    translated_text = "Error: API Key Gemini belum dikonfigurasi di file .env"
                    
            elif model_choice == 'groq':
                if groq_key:
                    try:
                        chat_completion = groq_client.chat.completions.create(
                            messages=[{"role": "user", "content": prompt}],
                            model="llama-3.3-70b-versatile",
                            temperature=0.3,
                        )
                        translated_text = chat_completion.choices[0].message.content
                    except Exception as e:
                        translated_text = f"⚠️ Error dari Groq: {str(e)}"
                else:
                    translated_text = "Error: API Key Groq belum dikonfigurasi di file .env"
            
            return jsonify({
                'success': True,
                'arabic_text': preview_arabic,
                'translated_text': translated_text
            })
            
        except Exception as e:
            if os.path.exists(filepath):
                os.remove(filepath)
            return jsonify({'error': f"Gagal memproses: {str(e)}"}), 500
    else:
        return jsonify({'error': 'Format file wajib .epub'}), 400

# ROUTE 2: UNTUK CHATBOT RAG (Tanya Jawab Buku)
@app.route('/chat', methods=['POST'])
def chat_with_book():
    global CURRENT_BOOK_TEXT
    
    data = request.get_json()
    user_message = data.get('message')
    
    # Mengambil pilihan model dari data JSON yang dikirim saat chat
    model_choice = data.get('model_choice', 'gemini')
    
    if not CURRENT_BOOK_TEXT:
        return jsonify({'error': 'Sistem belum membaca buku. Silakan upload dan proses EPUB terlebih dahulu.'}), 400

    try:
        rag_prompt = (
            f"Kamu adalah Asisten AI Literasi yang bertugas membantu pengguna memahami sebuah buku. "
            f"Jawablah pertanyaan pengguna di bawah ini HANYA BERDASARKAN teks buku yang disediakan. "
            f"Jika jawabannya tidak ada di dalam teks buku, katakan dengan sopan bahwa informasinya tidak ditemukan di dalam buku ini. "
            f"Jawablah dengan format Markdown yang rapi.\n\n"
            f"PENTING: Kamu HARUS menjawab menggunakan bahasa yang sama dengan bahasa yang digunakan oleh pengguna pada bagian PERTANYAAN PENGGUNA di bawah ini.\n\n"
            f"PERTANYAAN PENGGUNA:\n{user_message}\n\n"
            f"TEKS BUKU (REFERENSI):\n{CURRENT_BOOK_TEXT[:80000]}"
        )
        jawaban_ai = ""
        
        # LOGIKA PEMILIHAN MODEL UNTUK CHATBOT
        if model_choice == 'gemini':
            if not gemini_key:
                return jsonify({'error': 'API Key Gemini belum dikonfigurasi.'}), 400
                
            nama_model_aktif = get_active_gemini_model()
            model = genai.GenerativeModel(nama_model_aktif)
            response = model.generate_content(rag_prompt)
            
            try:
                jawaban_ai = response.text
            except ValueError:
                jawaban_ai = "Maaf, sistem keamanan Google memblokir jawaban ini karena terdeteksi mengandung materi berhak cipta."
                
        elif model_choice == 'groq':
            if not groq_key:
                return jsonify({'error': 'API Key Groq belum dikonfigurasi.'}), 400
                
            chat_completion = groq_client.chat.completions.create(
                messages=[{"role": "user", "content": rag_prompt}],
                model="llama-3.3-70b-versatile",
                temperature=0.5,
            )
            jawaban_ai = chat_completion.choices[0].message.content
            
        return jsonify({'success': True, 'response': jawaban_ai})
        
    except Exception as e:
        return jsonify({'error': f"Gagal menjawab: {str(e)}"}), 500

if __name__ == '__main__':
    app.run(debug=True)
