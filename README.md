
```
DeepLingo
├─ backend
│  ├─ .env
│  ├─ app
│  │  ├─ cedict_ts.u8
│  │  ├─ core
│  │  │  ├─ config.py
│  │  │  ├─ exceptions.py
│  │  │  ├─ logging.py
│  │  │  └─ __pycache__
│  │  │     ├─ config.cpython-313.pyc
│  │  │     └─ logging.cpython-313.pyc
│  │  ├─ db
│  │  │  ├─ neo4j.py
│  │  │  ├─ supabase.py
│  │  │  └─ __pycache__
│  │  │     ├─ neo4j.cpython-313.pyc
│  │  │     └─ supabase.cpython-313.pyc
│  │  ├─ features
│  │  │  ├─ channels
│  │  │  │  ├─ repository.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ repository.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  ├─ dictionary
│  │  │  │  ├─ repository.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ repository.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  ├─ library
│  │  │  │  ├─ repository.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ repository.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  ├─ shadowing
│  │  │  │  ├─ exceptions.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ exceptions.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  ├─ subtitles
│  │  │  │  ├─ repository.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ repository.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  ├─ videos
│  │  │  │  ├─ exceptions.py
│  │  │  │  ├─ repository.py
│  │  │  │  ├─ router.py
│  │  │  │  ├─ schemas.py
│  │  │  │  ├─ service.py
│  │  │  │  └─ __pycache__
│  │  │  │     ├─ exceptions.cpython-313.pyc
│  │  │  │     ├─ repository.cpython-313.pyc
│  │  │  │     ├─ router.cpython-313.pyc
│  │  │  │     ├─ schemas.cpython-313.pyc
│  │  │  │     └─ service.cpython-313.pyc
│  │  │  └─ vocabulary
│  │  │     ├─ repository.py
│  │  │     ├─ router.py
│  │  │     ├─ schemas.py
│  │  │     ├─ service.py
│  │  │     └─ __pycache__
│  │  │        ├─ repository.cpython-313.pyc
│  │  │        ├─ router.cpython-313.pyc
│  │  │        ├─ schemas.cpython-313.pyc
│  │  │        └─ service.cpython-313.pyc
│  │  ├─ import_cedict.py
│  │  ├─ main.py
│  │  ├─ router
│  │  ├─ services
│  │  │  ├─ ai
│  │  │  │  ├─ grammar_analyzer.py
│  │  │  │  ├─ nlp
│  │  │  │  │  ├─ gemini_service.py
│  │  │  │  │  └─ __pycache__
│  │  │  │  │     └─ gemini_service.cpython-313.pyc
│  │  │  │  └─ __pycache__
│  │  │  │     └─ grammar_analyzer.cpython-313.pyc
│  │  │  └─ video
│  │  │     ├─ youtube_service.py
│  │  │     └─ __pycache__
│  │  │        └─ youtube_service.cpython-313.pyc
│  │  ├─ utils
│  │  ├─ workers
│  │  │  ├─ video_processor.py
│  │  │  └─ __pycache__
│  │  │     └─ video_processor.cpython-313.pyc
│  │  └─ __pycache__
│  │     └─ main.cpython-313.pyc
│  ├─ app.log
│  ├─ requirements.txt
│  ├─ scripts
│  ├─ test
│  └─ venv
└─ mobile_app
│  ├─ lib
│  │  ├─ core
│  │  │  ├─ constants
│  │  │  │  └─ api_constants.dart
│  │  │  ├─ errors
│  │  │  │  ├─ error_mapper.dart
│  │  │  │  ├─ exceptions.dart
│  │  │  │  └─ failures.dart
│  │  │  ├─ navigation
│  │  │  ├─ services
│  │  │  │  ├─ api
│  │  │  │  ├─ local
│  │  │  │  └─ media
│  │  │  └─ utils
│  │  ├─ features
│  │  │  ├─ graph_dictionary
│  │  │  ├─ home
│  │  │  │  ├─ data
│  │  │  │  │  ├─ datasources
│  │  │  │  │  │  ├─ home_remote_datasource.dart
│  │  │  │  │  │  └─ home_remote_datasource_impl.dart
│  │  │  │  │  ├─ models
│  │  │  │  │  │  ├─ channel_model.dart
│  │  │  │  │  │  └─ video_model.dart
│  │  │  │  │  └─ repositories
│  │  │  │  │     └─ home_repository_impl.dart
│  │  │  │  ├─ domain
│  │  │  │  │  ├─ entities
│  │  │  │  │  │  ├─ channel.dart
│  │  │  │  │  │  └─ video.dart
│  │  │  │  │  ├─ repositories
│  │  │  │  │  │  └─ home_repository.dart
│  │  │  │  │  └─ usecases
│  │  │  │  │     └─ import_video.dart
│  │  │  │  └─ presentation
│  │  │  │     ├─ blocs
│  │  │  │     │  └─ home
│  │  │  │     │     ├─ home_bloc.dart
│  │  │  │     │     ├─ home_event.dart
│  │  │  │     │     └─ home_state.dart
│  │  │  │     ├─ pages
│  │  │  │     │  └─ home_page.dart
│  │  │  │     └─ widgets
│  │  │  │        ├─ featured_channels_section.dart
│  │  │  │        ├─ search_bar_widget.dart
│  │  │  │        ├─ video_card.dart
│  │  │  │        └─ video_grid.dart
│  │  │  └─ video_player
│  │  │     ├─ data
│  │  │     │  ├─ datasources
│  │  │     │  │  └─ subtitle_remote_datasource.dart
│  │  │     │  ├─ models
│  │  │     │  │  └─ subtitle_model.dart
│  │  │     │  └─ repositories
│  │  │     │     └─ subtitle_repository_impl.dart
│  │  │     ├─ domain
│  │  │     │  ├─ entities
│  │  │     │  │  └─ subtitle.dart
│  │  │     │  └─ repositories
│  │  │     │     └─ subtitle_repository.dart
│  │  │     └─ presentation
│  │  │        └─ pages
│  │  │           ├─ practice_page.dart
│  │  │           └─ video_player_page.dart
│  │  ├─ injection_container.dart
│  │  ├─ main.dart
│  │  └─ widgets
│  │     ├─ dictionary_popup.dart
│  │     ├─ error_view.dart
│  │     ├─ language_widgets.dart
│  │     ├─ loading_indicator.dart
│  │     ├─ ruby_text_widget.dart
│  │     └─ subtitle_card_widget.dart
│  ├─ mobile_app.iml
│  ├─ pubspec.lock
│  ├─ pubspec.yaml
│  ├─ README.md
│  ├─ test
│  │  └─ widget_test.dart
│  └─ web
│     ├─ favicon.png
│     ├─ icons
│     │  ├─ Icon-192.png
│     │  ├─ Icon-512.png
│     │  ├─ Icon-maskable-192.png
│     │  └─ Icon-maskable-512.png
│     ├─ index.html
│     └─ manifest.json
└─ README.md

```