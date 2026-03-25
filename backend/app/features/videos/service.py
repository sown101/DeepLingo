from app.features.videos.schemas import (
    VideoCreateRequest, 
    VideoDetailResponse,
    VideoListItem,
    ProcessingStatus,
    SourceType,
    SubtitleSegment,
    VocabularyItem
)
from app.features.videos.exceptions import VideoNotFoundException, VideoDownloadError
from app.features.videos.repository import VideoRepository
from app.features.subtitles.repository import SubtitleRepository
from app.services.video.youtube_service import YouTubeService
from app.services.ai.grammar_analyzer import GrammarAnalyzer
from typing import List, Optional, Dict
import logging

logger = logging.getLogger(__name__)


class VideoService:
    def __init__(self):
        self.youtube = YouTubeService()
        self.video_repo = VideoRepository()
        self.subtitle_repo = SubtitleRepository()

    # ============================================
    # Helper Methods - Subtitle Parsing
    # ============================================

    def _parse_subtitle_from_db(self, sub: dict) -> SubtitleSegment:
        """
        Parse subtitle from database format (JSONB wrappers) to API format
        
        ⭐ Database uses wrapper objects:
        - vocabulary: {"words": [...]}
        - grammar_notes: {"notes": [...]}
        
        ⭐ API response uses flat arrays:
        - vocabulary: [...]
        - grammar_notes: [...]
        """
        return SubtitleSegment.from_db_row(sub)

    def _extract_unique_vocabulary(
        self, 
        subtitles: List[SubtitleSegment], 
        max_items: int = 50
    ) -> List[VocabularyItem]:
        """Extract unique vocabulary items from subtitles"""
        vocab_map = {}  # word -> VocabularyItem
        
        for sub in subtitles:
            for vocab in sub.vocabulary:
                word = vocab.word.lower()
                if word not in vocab_map:
                    vocab_map[word] = vocab
                    
                    if len(vocab_map) >= max_items:
                        break
            
            if len(vocab_map) >= max_items:
                break
        
        return list(vocab_map.values())

    def _calculate_difficulty_distribution(
        self, 
        subtitles_data: List[dict]
    ) -> Dict[str, int]:
        """Calculate difficulty level distribution"""
        distribution = {}
        
        for sub in subtitles_data:
            level = sub.get("difficulty_level")
            if level:
                distribution[level] = distribution.get(level, 0) + 1
        
        return distribution

    # ============================================
    # Public Methods
    # ============================================

    async def get_featured_videos(
        self,
        category: str = None,
        limit: int = 20,
        language: str = None  # ⭐ NEW: Filter by language
    ) -> List[VideoListItem]:
        """
        Lấy danh sách featured videos
        
        Args:
            category: Video category (education, entertainment, etc.)
            limit: Maximum number of videos
            language: Filter by original language (en, zh, ja, ko)
        """
        try:
            # Get completed videos
            videos_data = await self.video_repo.get_all(
                source_type='featured',
                processing_status='ai_ready',  # ⭐ Use ai_ready instead of completed
                limit=limit
            )
            
            # Fallback: get any completed videos
            if not videos_data:
                videos_data = await self.video_repo.get_all(
                    processing_status='ai_ready',
                    limit=limit
                )
            
            result = []
            for video in videos_data:
                # Filter by language if specified
                if language and video.get('original_language') != language:
                    continue
                
                # Extract channel name from description
                description = video.get('description', '')
                channel_name = 'Unknown Channel'
                if description and description.startswith('Channel: '):
                    channel_name = description.replace('Channel: ', '').strip()
                
                # Get quick stats
                stats = await self.subtitle_repo.get_video_stats(video['video_id'])
                
                result.append(VideoListItem(
                    video_id=video['video_id'],
                    title=video['title'],
                    channel_name=channel_name,
                    thumbnail_url=video['thumbnail_url'],
                    duration=video.get('duration', 0) or 0,
                    view_count=video.get('view_count', 0) or 0,
                    original_language=video.get('original_language', 'en'),
                    available_translations=video.get('available_translations', ['vi']),
                    processing_status=video['processing_status'],
                    has_transcript=video.get('has_transcript', False),
                    has_ai_analysis=video.get('has_ai_analysis', False),
                    total_segments=stats.get('total_segments', 0),
                    is_in_library=False
                ))
            
            return result
            
        except Exception as e:
            logger.error(f"Error getting featured videos: {e}")
            return []

    async def import_video(
        self, 
        url: str, 
        user_id: str = None,
        target_languages: List[str] = None,  # ⭐ NEW: Specify translation languages
        process_immediately: bool = False
    ) -> VideoDetailResponse:
        """
        Import video từ YouTube URL với multi-language support
        
        Args:
            url: YouTube URL
            user_id: User ID (if authenticated)
            target_languages: Target languages for translation ["vi", "zh", "ja"]
            process_immediately: Process sync (for testing) or queue (production)
        """
        if target_languages is None:
            target_languages = ["vi", "zh"]  # Default: Vietnamese + Chinese
        
        try:
            url_str = str(url) if not isinstance(url, str) else url
            video_id = self.youtube.extract_video_id(url_str)
            
            # Check if already exists
            existing = await self.video_repo.get_by_video_id(video_id)
            if existing:
                logger.info(f"Video {video_id} already exists")
                return await self.get_video_detail(video_id, user_id)
            
            # Get metadata from YouTube
            metadata = self.youtube.get_video_metadata(url_str)
            
            # Get duration from transcript (more accurate)
            duration = 0
            try:
                duration = self._get_duration_from_transcript(video_id)
            except Exception as e:
                logger.warning(f"Could not get duration from transcript: {e}")
                duration = metadata.get('duration', 0) or 0
            
            # Detect original language from metadata
            # original_language = "en"  # Default
            original_language = self.youtube.detect_video_language(video_id)
            # TODO: Implement language detection from video metadata
            
            video_data = {
                "video_id": video_id,
                "title": metadata.get('title'),
                "description": f"Channel: {metadata.get('uploader', 'Unknown')}",
                "thumbnail_url": metadata.get('thumbnail'),
                "duration": duration,
                "view_count": metadata.get('view_count', 0) or 0,
                "processing_status": "pending",
                "original_language": original_language,  # ⭐ NEW
                "available_translations": [],  # ⭐ Will be set by trigger
                "source_type": "user_import",
                "imported_by": user_id
            }
            
            logger.info(f"📹 Creating video: {video_id} (duration: {duration}s, lang: {original_language})")
            video = await self.video_repo.create(video_data)
            
            # Queue for processing with language preferences
            if process_immediately:
                logger.info(f"🔄 Processing video immediately: {video_id}")
                await self._process_video_sync(video_id, target_languages)
            else:
                try:
                    from app.workers.video_processor import process_video_async
                    # ⭐ Pass target_languages to Celery task
                    # Worker nhận user_language: str (ngôn ngữ chính cần dịch)
                    # target_languages[0] là ngôn ngữ user chọn trong dialog import
                    primary_language = target_languages[0] if target_languages else "vi"
                    process_video_async.delay(video_id, primary_language)
                    logger.info(f"✅ Queued processing for video {video_id} | primary={primary_language}")
                except Exception as e:
                    logger.warning(f"⚠️ Could not queue: {e}. Processing immediately...")
                    await self._process_video_sync(video_id, target_languages)
            
            return await self.get_video_detail(video_id, user_id)
            
        except Exception as e:
            logger.error(f"Service error: {e}", exc_info=True)
            raise VideoDownloadError(f"Không thể xử lý video: {str(e)}")
        
    def _build_transcript_language_priority(self, lang: str) -> list[str]:
        lang = (lang or "en").lower()
        if lang == "zh":
            return ["zh-Hans", "zh-CN", "zh", "zh-Hant", "zh-TW", "en"]
        if lang == "ja":
            return ["ja", "en"]
        if lang == "ko":
            return ["ko", "en"]
        if lang == "vi":
            return ["vi", "en"]
        return ["en", "en-US", "en-GB"]

    def _get_duration_from_transcript(self, video_id: str) -> int:
        """Get video duration from transcript (more accurate than oEmbed) - compatible with youtube-transcript-api >= 1.2.x"""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi

            ytt_api = YouTubeTranscriptApi()
            fetched = ytt_api.fetch(
                video_id,
                languages=["en", "en-US", "en-GB", "zh", "ja", "ko"]
            )

            raw = fetched.to_raw_data()  # list[dict]: text/start/duration
            if raw:
                last = raw[-1]
                duration = int((last.get("start", 0) or 0) + (last.get("duration", 0) or 0))
                logger.info(f"📊 Got duration from transcript: {duration}s")
                return duration

            return 0

        except Exception as e:
            logger.warning(f"Could not get duration from transcript: {e}")
            return 0

    async def _process_video_sync(
        self, 
        video_id: str,
        target_languages: List[str] = None  # ⭐ NEW
    ):
        """
        Xử lý video đồng bộ (không dùng Celery)
        
        ⚠️ For production, use Celery task instead!
        This is only for testing or when Celery is not available.
        """
        if target_languages is None:
            target_languages = ["vi", "zh"]
        
        grammar = GrammarAnalyzer()
        
        try:
            await self.video_repo.update_status(video_id, "pending")
            
            # Get transcript (auto-merged into sentences)
            video = await self.video_repo.get_by_video_id(video_id)
            original_language = (video.get("original_language") if video else None) or "en"
            preferred = self._build_transcript_language_priority(original_language)

            transcript = self.youtube.get_transcript_detailed(video_id, languages=preferred)
            if not transcript:
                raise Exception("No transcript available")
            
            # Update duration from transcript
            try:
                last_segment = transcript[-1]
                actual_duration = int(last_segment['start'] + last_segment['duration'])
                await self.video_repo.update(video_id, {'duration': actual_duration})
                logger.info(f"📊 Updated duration to {actual_duration}s")
            except Exception as e:
                logger.warning(f"Could not update duration: {e}")
            
            # Process subtitles (only first 10 for quick test)
            for segment in transcript[:10]:
                analysis = await grammar.analyze_sentence(
                    segment['text'],
                    include_translation=True,
                    include_structure=False,  # Optional for faster processing
                    target_languages=target_languages  # ⭐ Multi-language
                )
                
                # ⭐ Build subtitle data with JSONB wrappers
                subtitle_data = {
                    "video_id": video_id,
                    "start_time": segment['start'],
                    "end_time": segment['start'] + segment['duration'],
                    "sequence_number": segment['sequence_number'],
                    "text": segment['text'],
                    
                    # ⭐ Translations JSONB
                    "translations": {},
                    "romanizations": {},
                    
                    # ⭐ Vocabulary wrapper: {"words": [...]}
                    "vocabulary": {
                        "words": analysis.get('vocabulary', [])
                    },
                    
                    # ⭐ Grammar notes wrapper: {"notes": [...]}
                    "grammar_notes": {
                        "notes": analysis.get('grammar_notes', [])
                    },
                    
                    # Sentence structure (can be empty {})
                    "sentence_structure": analysis.get('sentence_structure', {}),
                    
                    # Flags
                    "has_slang": analysis.get('has_slang', False),
                    "has_idiom": analysis.get('has_idiom', False),
                    "has_grammar_error": analysis.get('has_grammar_error', False),
                    "difficulty_level": analysis.get('difficulty_level', 'B1'),
                }
                
                # Add translations to JSONB
                for lang in target_languages:
                    trans_key = f"translation_{lang}"
                    val = analysis.get(trans_key)
                    if isinstance(val, str) and val.strip():
                        subtitle_data["translations"][lang] = val
                
                # Add romanizations if applicable
                pinyin = analysis.get("pinyin")
                if isinstance(pinyin, str) and pinyin.strip():
                    subtitle_data["romanizations"]["pinyin"] = pinyin

                romaji = analysis.get("romaji")
                if isinstance(romaji, str) and romaji.strip():
                    subtitle_data["romanizations"]["romaji"] = romaji
                
                await self.subtitle_repo.create(subtitle_data)
            
            # Mark as completed
            await self.video_repo.update_status(video_id, "ai_ready")
            await self.video_repo.update_flags(
                video_id, 
                has_transcript=True, 
                has_ai_analysis=True
            )
            
            logger.info(f"✅ Video {video_id} processed successfully!")
            
        except Exception as e:
            logger.error(f"❌ Processing failed: {e}")
            await self.video_repo.update_status(video_id, "failed")
            # Store error message
            await self.video_repo.update(video_id, {
                "processing_error": str(e)[:500]
            })
            raise

    async def get_video_detail(
        self, 
        video_id: str, 
        user_id: str = None,
        include_subtitles: bool = True,  # ⭐ NEW: Optional subtitle loading
        subtitle_limit: int = 50  # ⭐ NEW: Limit subtitles for performance
    ) -> VideoDetailResponse:
        """
        Lấy chi tiết video với multi-language support
        
        Args:
            video_id: Video ID
            user_id: User ID (for personalization)
            include_subtitles: Load subtitles (set False for list views)
            subtitle_limit: Max number of subtitles to load
        """
        video = await self.video_repo.get_by_video_id(video_id)
        if not video:
            raise VideoNotFoundException(f"Video {video_id} not found")
        
        subtitles = []
        difficulty_distribution = {}
        
        if include_subtitles and video.get('has_transcript'):
            subtitle_data = await self.subtitle_repo.get_by_video(video_id)
            
            # Parse subtitles (limit for performance)
            for sub in subtitle_data[:subtitle_limit]:
                try:
                    parsed_sub = self._parse_subtitle_from_db(sub)
                    subtitles.append(parsed_sub)
                except Exception as e:
                    logger.error(f"Error parsing subtitle {sub.get('id')}: {e}")
            
            # Calculate difficulty distribution
            difficulty_distribution = self._calculate_difficulty_distribution(subtitle_data)
        
        # Extract unique vocabulary
        ai_vocabulary = []
        if subtitles:
            ai_vocabulary = self._extract_unique_vocabulary(subtitles, max_items=30)
        
        # Extract channel name from description
        description = video.get('description', '')
        channel_name = 'Unknown Channel'
        if description and description.startswith('Channel: '):
            channel_name = description.replace('Channel: ', '').strip()
        
        return VideoDetailResponse(
            video_id=video['video_id'],
            title=video['title'],
            channel_name=channel_name,
            thumbnail_url=video['thumbnail_url'],
            duration=video.get('duration', 0) or 0,
            view_count=video.get('view_count', 0) or 0,
            published_at=video.get('published_at'),
            
            # ⭐ Multi-language
            original_language=video.get('original_language', 'en'),
            available_translations=video.get('available_translations', ['vi']),
            
            # Processing
            processing_status=video['processing_status'],
            processing_error=video.get('processing_error'),
            has_transcript=video.get('has_transcript', False),
            has_ai_analysis=video.get('has_ai_analysis', False),
            
            # Content
            subtitles=subtitles,
            ai_vocabulary=ai_vocabulary,
            
            # ⭐ Statistics
            total_segments=len(subtitles),
            difficulty_distribution=difficulty_distribution,
            
            # User-specific
            is_in_library=False,
            watch_progress=0.0
        )

    async def get_all_videos(
        self,
        source_type: str = None,
        processing_status: str = None,
        original_language: str = None,  # ⭐ NEW: Filter by language
        limit: int = 50
    ) -> List[VideoListItem]:
        """
        Lấy tất cả videos (bao gồm cả user_import)
        
        Args:
            source_type: featured, user_import, trending
            processing_status: pending, transcript_ready, ai_ready, failed
            original_language: en, zh, ja, ko
            limit: Max videos to return
        """
        try:
            videos_data = await self.video_repo.get_all(
                source_type=source_type,
                processing_status=processing_status,
                limit=limit
            )
            
            result = []
            for video in videos_data:
                # Filter by language if specified
                if original_language and video.get('original_language') != original_language:
                    continue
                
                # Extract channel name from description
                description = video.get('description', '')
                channel_name = 'Unknown Channel'
                if description and description.startswith('Channel: '):
                    channel_name = description.replace('Channel: ', '').strip()
                
                # Get quick stats
                stats = await self.subtitle_repo.get_video_stats(video['video_id'])
                
                result.append(VideoListItem(
                    video_id=video['video_id'],
                    title=video['title'],
                    channel_name=channel_name,
                    thumbnail_url=video['thumbnail_url'],
                    duration=video.get('duration', 0) or 0,
                    view_count=video.get('view_count', 0) or 0,
                    original_language=video.get('original_language', 'en'),
                    available_translations=video.get('available_translations', ['vi']),
                    processing_status=video['processing_status'],
                    has_transcript=video.get('has_transcript', False),
                    has_ai_analysis=video.get('has_ai_analysis', False),
                    total_segments=stats.get('total_segments', 0),
                    is_in_library=False
                ))
            
            return result
            
        except Exception as e:
            logger.error(f"Error getting all videos: {e}")
            return []