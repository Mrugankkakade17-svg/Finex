import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/paper_trading_models.dart';

class PaperTradingException implements Exception {
  final String code;
  final String message;
  final int statusCode;

  const PaperTradingException({
    required this.code,
    required this.message,
    this.statusCode = 400,
  });

  @override
  String toString() => 'PaperTradingException($code, $statusCode): $message';
}

class PaperTradingService {
  static final Uri _defaultBaseUri = Uri.parse(
    const String.fromEnvironment(
      'FINEX_API_BASE_URL',
      defaultValue: 'http://127.0.0.1:8000',
    ),
  );

  final Uri baseUri;
  final http.Client _client;
  final Future<String?> Function()? tokenProvider;

  PaperTradingService({Uri? baseUri, http.Client? client, this.tokenProvider})
    : baseUri = baseUri ?? _defaultBaseUri,
      _client = client ?? http.Client();

  Future<Map<String, String>> _headers() async {
    final token = tokenProvider != null ? await tokenProvider!() : null;
    if (token == null || token.trim().isEmpty) {
      throw const PaperTradingException(
        code: 'UNAUTHENTICATED',
        message: 'Authentication required. No valid session bearer token.',
        statusCode: 401,
      );
    }
    return {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'Authorization': 'Bearer ${token.trim()}',
    };
  }

  Future<PaperAccount> getAccount() async {
    final uri = baseUri.resolve('/api/v1/paper/account');
    final response = await _client.get(uri, headers: await _headers());
    final raw = _decodeOrThrow(response, expectedStatuses: [200]);
    return PaperAccount.fromJson(raw as Map<String, dynamic>);
  }

  Future<List<PaperPosition>> getPositions() async {
    final uri = baseUri.resolve('/api/v1/paper/positions');
    final response = await _client.get(uri, headers: await _headers());
    final raw = _decodeOrThrow(response, expectedStatuses: [200]);
    // Backend wraps the list directly in `data`: {"data": [...]}
    if (raw is List) {
      return raw
          .map((e) => PaperPosition.fromJson(e as Map<String, dynamic>))
          .toList();
    }
    return <PaperPosition>[];
  }

  Future<List<PaperOrder>> getOrders({int limit = 20}) async {
    final uri = baseUri.replace(
      path: '/api/v1/paper/orders',
      queryParameters: {'limit': limit.toString()},
    );
    final response = await _client.get(uri, headers: await _headers());
    final raw = _decodeOrThrow(response, expectedStatuses: [200]);
    // Backend wraps the list directly in `data`: {"data": [...]}
    if (raw is List) {
      return raw
          .map((e) => PaperOrder.fromJson(e as Map<String, dynamic>))
          .toList();
    }
    return <PaperOrder>[];
  }

  Future<PaperOrder> submitOrder(PaperOrderRequest request) async {
    final uri = baseUri.resolve('/api/v1/paper/orders');
    final response = await _client.post(
      uri,
      headers: await _headers(),
      body: jsonEncode(request.toJson()),
    );
    // Backend returns 201 for new order, 200 for replayed idempotent order
    final raw = _decodeOrThrow(response, expectedStatuses: [200, 201]);
    return PaperOrder.fromJson(raw as Map<String, dynamic>);
  }

  /// Decode the response body and extract the `data` field if the status
  /// matches, or throw [PaperTradingException] on error.  Returns [Object?]
  /// so callers can safely cast to either `List` or `Map<String, dynamic>`.
  Object? _decodeOrThrow(
    http.Response response, {
    required List<int> expectedStatuses,
  }) {
    Map<String, dynamic>? body;
    try {
      body = jsonDecode(response.body) as Map<String, dynamic>?;
    } catch (_) {
      // not JSON
    }

    if (expectedStatuses.contains(response.statusCode)) {
      return body?.containsKey('data') == true ? body!['data'] : body;
    }

    final code = (body?['error_code'] ?? body?['code'] ?? 'ERROR').toString();
    final message =
        (body?['message'] ?? body?['detail'] ?? 'An error occurred').toString();
    throw PaperTradingException(
      code: code,
      message: message,
      statusCode: response.statusCode,
    );
  }
}
