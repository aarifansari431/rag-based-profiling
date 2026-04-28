import os
import glob
import re
from sentence_transformers import SentenceTransformer
import chromadb
from PyPDF2 import PdfReader
from docx import Document

def parse_resume(file_path):
    if file_path.endswith('.pdf'):
        with open(file_path, 'rb') as f:
            reader = PdfReader(f)
            text = ''
            for page in reader.pages:
                text += page.extract_text()
    elif file_path.endswith('.docx'):
        doc = Document(file_path)
        text = '\n'.join([para.text for para in doc.paragraphs])
    elif file_path.endswith('.txt'):
        with open(file_path, 'r') as f:
            text = f.read()
    else:
        raise ValueError("Unsupported file type")
    return text

def chunk_resume(text):
    sections = {}
    lines = text.split('\n')
    current_section = None
    for line in lines:
        line = line.strip()
        if line.lower().startswith('education:'):
            current_section = 'Education'
            sections[current_section] = ''
        elif line.lower().startswith('experience:'):
            current_section = 'Experience'
            sections[current_section] = ''
        elif line.lower().startswith('skills:'):
            current_section = 'Skills'
            sections[current_section] = ''
        elif current_section:
            sections[current_section] += line + ' '
    return sections

def extract_metadata(text):
    metadata = {}
    name_match = re.search(r'Name:\s*(.*)', text, re.IGNORECASE)
    if name_match:
        metadata['name'] = name_match.group(1).strip()
    
    skills_match = re.search(r'Skills:(.*?)(?=Education:|Experience:|$)', text, re.DOTALL | re.IGNORECASE)
    if skills_match:
        skills_text = skills_match.group(1)
        skills = [line.strip().lstrip('-').strip() for line in skills_text.split('\n') if line.strip()]
        metadata['skills'] = skills
    
    exp_match = re.search(r'Experience:(.*?)(?=Education:|Skills:|$)', text, re.DOTALL | re.IGNORECASE)
    if exp_match:
        exp_text = exp_match.group(1)
        years = re.findall(r'\((\d+)\s*years?\)', exp_text, re.IGNORECASE)
        if years:
            metadata['years_experience'] = max(int(y) for y in years)
        else:
            metadata['years_experience'] = 0
    
    edu_match = re.search(r'Education:(.*?)(?=Experience:|Skills:|$)', text, re.DOTALL | re.IGNORECASE)
    if edu_match:
        edu_text = edu_match.group(1)
        metadata['education'] = [line.strip() for line in edu_text.split('\n') if line.strip()]
    
    return metadata

def setup_rag(resume_folder):
    model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
    client = chromadb.PersistentClient(path="./chroma_db")
    collection = client.get_or_create_collection(name="resumes")
    
    for file_path in glob.glob(os.path.join(resume_folder, '*')):
        if not os.path.isfile(file_path):
            continue
        text = parse_resume(file_path)
        sections = chunk_resume(text)
        metadata = extract_metadata(text)
        
        documents = []
        ids = []
        metadatas = []
        for sec, content in sections.items():
            if content:
                documents.append(content)
                ids.append(f"{os.path.basename(file_path)}_{sec}")
                metadatas.append({**metadata, 'section': sec, 'file_path': file_path})
        
        if documents:
            embeddings = model.encode(documents)
            collection.add(
                documents=documents,
                embeddings=embeddings.tolist(),
                metadatas=metadatas,
                ids=ids
            )
    
    return collection

if __name__ == "__main__":
    setup_rag("resumes")