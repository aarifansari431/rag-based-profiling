import json
import re
from sentence_transformers import SentenceTransformer
import chromadb
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

def embed_text(model, text):
    return model.encode([text])[0]

def hybrid_search(collection, model, jd_embedding, jd_text, top_k=10, keyword_weight=0.5):
    results = collection.query(
        query_embeddings=[jd_embedding.tolist()],
        n_results=top_k * 2  # Get more for filtering
    )
    
    semantic_scores = {id_: 1 - dist for id_, dist in zip(results['ids'][0], results['distances'][0])}  # similarity
    
    all_docs = collection.get(include=['documents', 'metadatas'])
    docs = all_docs['documents']
    ids = all_docs['ids']
    
    vectorizer = TfidfVectorizer(stop_words='english')
    tfidf_matrix = vectorizer.fit_transform(docs)
    jd_tfidf = vectorizer.transform([jd_text])
    keyword_scores = cosine_similarity(jd_tfidf, tfidf_matrix)[0]
    keyword_dict = {id_: score for id_, score in zip(ids, keyword_scores)}
    
    combined_scores = {}
    for id_ in semantic_scores:
        sem_score = semantic_scores[id_]
        key_score = keyword_dict.get(id_, 0)
        combined_scores[id_] = (1 - keyword_weight) * sem_score + keyword_weight * key_score
    
    sorted_ids = sorted(combined_scores, key=combined_scores.get, reverse=True)[:top_k]
    
    top_results = []
    for id_ in sorted_ids:
        idx = ids.index(id_)
        meta = all_docs['metadatas'][idx]
        doc = all_docs['documents'][idx]
        top_results.append({
            'id': id_,
            'metadata': meta,
            'document': doc,
            'score': combined_scores[id_]
        })
    
    return top_results

def score_match(similarity):
    return int(similarity * 100)

def parse_filter(filter_str):
    match = re.match(r'(\d+)\+\s*years?\s*(.*)', filter_str, re.IGNORECASE)
    if match:
        years = int(match.group(1))
        skill = match.group(2).strip()
        return {'min_years': years, 'required_skill': skill}
    return {}

def apply_filters(results, filters):
    filtered = []
    for res in results:
        meta = res['metadata']
        include = True
        if 'min_years' in filters and meta.get('years_experience', 0) < filters['min_years']:
            include = False
        if 'required_skill' in filters and filters['required_skill'].lower() not in [s.lower() for s in meta.get('skills', [])]:
            include = False
        if include:
            filtered.append(res)
    return filtered

def match_job(jd, resume_folder, filters=None, top_k=10):
    model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
    client = chromadb.PersistentClient(path="./chroma_db")
    collection = client.get_or_create_collection(name="resumes")
    
    jd_embedding = embed_text(model, jd)
    
    results = hybrid_search(collection, model, jd_embedding, jd, top_k=top_k)
    
    if filters:
        filter_dict = parse_filter(filters)
        results = apply_filters(results, filter_dict)
    
    top_matches = []
    for res in results[:top_k]:
        meta = res['metadata']
        score = score_match(res['score'])
        matched_skills = meta.get('skills', [])
        relevant_excerpts = [res['document']]
        reasoning = f"Strong match in {meta['section']} section with similarity score {score}."
        top_matches.append({
            "candidate_name": meta.get('name', 'Unknown'),
            "resume_path": meta['file_path'],
            "match_score": score,
            "matched_skills": matched_skills,
            "relevant_excerpts": relevant_excerpts,
            "reasoning": reasoning
        })
    
    output = {
        "job_description": jd,
        "top_matches": top_matches
    }
    
    return output

if __name__ == "__main__":
    jd = "We are looking for a Python developer with 5+ years experience in Machine Learning."
    result = match_job(jd, "resumes", filters="5+ years Python")
    print(json.dumps(result, indent=2))