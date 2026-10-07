import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';

import 'read_cache.dart';

/// Revalidates a kept-alive screen after a write marks the [ReadCache] stale.
///
/// Offstage shell branches run with tickers disabled, so a hidden screen defers
/// its reload until it becomes visible instead of refetching in the background.
mixin RevalidateWhenVisible<T extends StatefulWidget> on State<T> {
  ReadCache? _readCache;
  bool _visible = true;
  bool _pending = false;

  /// Reload in the background, keeping the currently displayed data.
  void revalidate();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _visible = TickerMode.valuesOf(context).enabled;
    final cache = _lookupCache();
    if (!identical(cache, _readCache)) {
      _readCache?.removeListener(_onStale);
      _readCache = cache?..addListener(_onStale);
    }
    if (_pending && _visible) {
      _pending = false;
      revalidate();
    }
  }

  void _onStale() {
    if (!mounted) return;
    if (_visible) {
      revalidate();
    } else {
      _pending = true;
    }
  }

  ReadCache? _lookupCache() {
    try {
      return Provider.of<ReadCache>(context, listen: false);
    } on ProviderNotFoundException {
      return null;
    }
  }

  @override
  void dispose() {
    _readCache?.removeListener(_onStale);
    super.dispose();
  }
}
