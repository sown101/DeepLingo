class RoleplayScenario {
  const RoleplayScenario(
    this.id,
    this.title,
    this.context,
    this.roles,
    this.goals,
  );
  final String id, title, context;
  final List<String> roles, goals;
  static List<RoleplayScenario> parse(Object? raw) {
    if (raw is! List || raw.length > 50) {
      throw const FormatException('Invalid scenarios');
    }
    final seen = <String>{};
    return List.unmodifiable(
      raw.map((item) {
        if (item is! Map) throw const FormatException('Invalid scenario');
        String text(String key) {
          final value = item[key];
          if (value is! String || value.trim().isEmpty) {
            throw const FormatException('Invalid scenario text');
          }
          return value;
        }

        List<String> pair(String key) {
          final value = item[key];
          if (value is! List ||
              value.length != 2 ||
              value.any((v) => v is! String || v.trim().isEmpty)) {
            throw const FormatException('Invalid scenario roles');
          }
          return List<String>.unmodifiable(value);
        }

        final id = text('id');
        if (!seen.add(id)) throw const FormatException('Duplicate scenario');
        return RoleplayScenario(
          id,
          text('title'),
          text('context'),
          pair('roles'),
          pair('goals'),
        );
      }),
    );
  }
}
