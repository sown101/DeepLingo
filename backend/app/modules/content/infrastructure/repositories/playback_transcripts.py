from app.platform.persistence import V3Repository


class PlaybackTranscriptRepository(V3Repository):
    table_name = "transcript_segments"

    def list_aggregate(self, transcript_id):
        # Page the join so long videos do not silently stop at the API row limit.
        # One mobile request; no per-segment repository requests.
        rows = []
        for offset in range(0, 10000, 500):
            result = (
                self.table()
                .select("id,sequence_number,text,start_ms,end_ms,"
                        "segment_translations(language_code,text),"
                        "segment_romanizations(text,romanization_systems(code,is_active)),"
                        "learning_objects(id,concept_id,start_codepoint,end_codepoint,evidence_text,"
                        "raw_ai_diagnostics,concepts(id,sense_key,language_code,type,metadata))")
                .eq("transcript_id", str(transcript_id))
                .order("sequence_number")
                .range(offset, offset + 499)
                .execute()
            )
            page = result.data or []
            rows.extend(page)
            if len(page) < 500:
                return rows
        raise ValueError("Transcript exceeds supported size")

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
