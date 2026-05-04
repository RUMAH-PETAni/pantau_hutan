import pypdf, json

reader = pypdf.PdfReader('C:/Prioritisasi_Alert/TN_GLAD Use Cases v5.pdf')
keywords = ['concern score', 'z-score', 'zscore', 'jenks', 'formula', 'bobot',
            'weight', 'grid', 'skor', 'prioritas', 'confidence', 'illegal',
            'ilegal', 'kawasan', 'konsesi', 'jalan', 'peringatan', 'indeks']

out = []
for i, page in enumerate(reader.pages):
    text = page.extract_text() or ''
    if any(kw in text.lower() for kw in keywords):
        out.append(f"=== PAGE {i+1} ===\n{text}\n")

with open('C:/Prioritisasi_Alert/data/pdf_extract.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(out))

print(f"Done. Extracted {len(out)} relevant pages.")
