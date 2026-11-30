import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../../../core/local_application/local_session.dart';
import '../../../shared/widgets/app_card.dart';
import '../../../shared/widgets/empty_view.dart';
import '../../../shared/widgets/error_view.dart';
import '../../../shared/widgets/loading_view.dart';
import '../models/market_models.dart';
import '../services/market_service.dart';

class WatchlistPage extends StatefulWidget {
  final LocalSession? session;
  final MarketService? service;
  final http.Client? client;

  const WatchlistPage({super.key, this.session, this.service, this.client});

  @override
  State<WatchlistPage> createState() => _WatchlistPageState();
}

class _WatchlistPageState extends State<WatchlistPage> {
  late MarketService _marketService;

  bool _loading = true;
  String? _error;
  List<WatchlistItem>? _items;

  @override
  void initState() {
    super.initState();
    _initService();
    _load();
  }

  void _initService() {
    if (widget.service != null) {
      _marketService = widget.service!;
    } else if (widget.session != null || widget.client != null) {
      _marketService = MarketService(
        client: widget.client,
        tokenProvider: widget.session != null
            ? () async => widget.session!.getBearerToken()
            : null,
      );
    } else {
      _marketService = MarketService.fixture();
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final result = await _marketService.getWatchlist();
      if (!mounted) return;
      setState(() => _items = result);
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = 'Unable to load your watchlist right now.');
    } finally {
      if (mounted) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _remove(String symbol) async {
    try {
      final updated = await _marketService.removeFromWatchlist(symbol);
      if (!mounted) return;
      setState(() => _items = updated);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Unable to remove $symbol from watchlist right now.'),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Watchlist'),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh),
            tooltip: 'Refresh',
            onPressed: _load,
          ),
        ],
      ),
      body: SafeArea(
        child: _buildBody(context),
      ),
    );
  }

  Widget _buildBody(BuildContext context) {
    if (_loading) {
      return const LoadingView(
        key: Key('watchlist-loading'),
        message: 'Loading your watchlist…',
      );
    }

    if (_error != null) {
      return ErrorView(
        key: const Key('watchlist-error'),
        message: _error!,
        onRetry: _load,
      );
    }

    final items = _items ?? const [];

    if (items.isEmpty) {
      return const EmptyView(
        key: Key('watchlist-empty'),
        title: 'Your watchlist is empty',
        message: 'Search for a security to add one.',
        icon: Icons.star_outline,
      );
    }

    return ListView.separated(
      padding: const EdgeInsets.all(20),
      itemCount: items.length,
      separatorBuilder: (_, _) => const SizedBox(height: 12),
      itemBuilder: (context, index) {
        final item = items[index];
        return AppCard(
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      item.symbol,
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(
                            fontWeight: FontWeight.bold,
                          ),
                    ),
                    if (item.name.trim().isNotEmpty &&
                        item.name.trim().toUpperCase() !=
                            item.symbol.toUpperCase())
                      Text(
                        item.name,
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                  ],
                ),
              ),
              IconButton(
                icon: const Icon(Icons.delete_outline),
                tooltip: 'Remove ${item.symbol} from watchlist',
                onPressed: () => _remove(item.symbol),
              ),
            ],
          ),
        );
      },
    );
  }
}
