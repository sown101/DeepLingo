from app.platform.persistence import V3Repository


class NotebookTopicWords(V3Repository):
    table_name = "saved_concepts"

    def owned_words(self, user_id, language, ids):
        rows = (self.table().select("concept_id,language_code,concepts!inner(canonical_text,language_code,metadata,type)")
                .eq("user_id", str(user_id)).in_("concept_id", [str(key) for key in ids])
                .eq("concepts.language_code", language).execute()).data or []
        result = []
        for row in rows:
            concept = row.get("concepts") or {}
            if row.get("language_code") not in (None, language) or concept.get("type") not in ("vocabulary", "expression"):
                continue
            metadata = concept.get("metadata") or {}
            gloss = metadata.get("sense_gloss") if isinstance(metadata, dict) else None
            result.append({"concept_id": row["concept_id"], "text": concept["canonical_text"][:120],
                           "meaning": gloss[:500] if isinstance(gloss, str) else None})
        return result

    def apply(self, user_id, language, group):
        return self.client.schema(self.schema).rpc("apply_notebook_topic_proposal", {
            "p_user_id": str(user_id), "p_language_code": language, "p_name": group.name,
            "p_concept_ids": [str(key) for key in group.concept_ids],
        }).execute().data
