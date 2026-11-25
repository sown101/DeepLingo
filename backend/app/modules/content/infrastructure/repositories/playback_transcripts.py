from app.modules.content.domain.catalog import MAX_TRANSCRIPT_SEGMENTS
from app.platform.persistence import V3Repository, fetch_pages


class PlaybackTranscriptRepository(V3Repository):
    table_name = "transcript_segments"

    def list_aggregate(self, transcript_id):
        # Keep join pages small because each segment includes nested data.
        query = (self.table()
                 .select("id,sequence_number,text,start_ms,end_ms,"
                         "segment_translations(language_code,text),"
                         "segment_romanizations(text,romanization_systems(code,is_active)),"
                         "learning_objects(id,concept_id,start_codepoint,end_codepoint,evidence_text,"
                         "raw_ai_diagnostics,concepts(id,sense_key,language_code,type,metadata))")
                 .eq("transcript_id", str(transcript_id)).order("sequence_number"))
        rows = fetch_pages(query, MAX_TRANSCRIPT_SEGMENTS + 1, page_size=500)
        if len(rows) > MAX_TRANSCRIPT_SEGMENTS:
            raise ValueError("Transcript exceeds supported size")
        return rows

    def grammar_window(self, transcript_id, segment_id, context_chars):
        columns = ("id,sequence_number,text,learning_objects(id,concept_id,start_codepoint,end_codepoint,"
                   "evidence_text,raw_ai_diagnostics,concepts(id,sense_key,language_code,type,metadata))")
        target = (self.table().select(columns).eq("transcript_id", str(transcript_id)).eq("id", str(segment_id))
                  .limit(1).execute().data or [])
        if not target:
            return []

        def neighbors(*, before):
            cursor = target[0]["sequence_number"]
            remaining = context_chars
            rows = []
            while remaining > 0:
                query = self.table().select(columns).eq("transcript_id", str(transcript_id))
                query = query.lt("sequence_number", cursor) if before else query.gt("sequence_number", cursor)
                page = query.order("sequence_number", desc=before).limit(32).execute().data or []
                for row in page:
                    rows.append(row)
                    remaining -= max(len(row["text"]), 1)
                    if remaining <= 0:
                        return rows
                if len(page) < 32:
                    break
                cursor = page[-1]["sequence_number"]
            return rows

        return [*reversed(neighbors(before=True)), *target, *neighbors(before=False)]
