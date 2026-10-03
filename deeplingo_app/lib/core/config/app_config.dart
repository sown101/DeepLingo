/// Build-time configuration; never ship a service-role key in a client build.
class AppConfig {
  const AppConfig({
    required this.apiBaseUrl,
    required this.supabaseUrl,
    required this.supabasePublishableKey,
  });
  final String apiBaseUrl;
  final String supabaseUrl;
  final String supabasePublishableKey;

  factory AppConfig.fromEnvironment() => const AppConfig(
    apiBaseUrl: String.fromEnvironment('DEEPLINGO_API_BASE_URL'),
    supabaseUrl: String.fromEnvironment('SUPABASE_URL'),
    supabasePublishableKey: String.fromEnvironment('SUPABASE_PUBLISHABLE_KEY'),
  );

  bool get isConfigured =>
      apiBaseUrl.endsWith('/api/v1/v3') &&
      Uri.tryParse(apiBaseUrl)?.hasScheme == true &&
      Uri.tryParse(supabaseUrl)?.hasScheme == true &&
      supabasePublishableKey.isNotEmpty;
}
