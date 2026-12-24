import 'package:material_ui/material_ui.dart';

/// As mesmas cores da web.
ThemeData dephusTheme(Brightness brightness) {
  Color pick(int light, int dark) => Color(brightness == Brightness.light ? light : dark);
  final page = pick(0xfff6f7f5, 0xff111514), panel = pick(0xffffffff, 0xff191f1d);
  final ink = pick(0xff17211e, 0xffe8edea), muted = pick(0xff5a6863, 0xff9aa8a2);
  final line = pick(0xffdde2de, 0xff2b3431), accent = pick(0xff0b6b57, 0xff5cc9ad);
  final scheme = ColorScheme(
    brightness: brightness,
    primary: accent,
    onPrimary: pick(0xffffffff, 0xff0c1c17),
    secondaryContainer: pick(0xffe2f0eb, 0xff1c332c),
    onSecondaryContainer: ink,
    secondary: accent,
    onSecondary: pick(0xffffffff, 0xff0c1c17),
    tertiaryContainer: pick(0xfffbf0d9, 0xff362c17),
    onTertiaryContainer: pick(0xff7a5200, 0xffe6bd6a),
    error: pick(0xffa8321f, 0xfff0907c),
    onError: pick(0xffffffff, 0xff2a0d07),
    surface: page,
    onSurface: ink,
    onSurfaceVariant: muted,
    surfaceContainer: panel,
    surfaceContainerHigh: panel,
    surfaceTint: Colors.transparent,
    outline: line,
    outlineVariant: line,
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(8));
  const size = Size(64, 48);
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: page,
    dividerTheme: DividerThemeData(color: line, space: 1, thickness: 1),
    appBarTheme: AppBarTheme(
      backgroundColor: page,
      foregroundColor: ink,
      centerTitle: false,
      scrolledUnderElevation: 0,
    ),
    navigationBarTheme: NavigationBarThemeData(backgroundColor: panel, elevation: 0),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(shape: shape, minimumSize: size),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        shape: shape,
        minimumSize: size,
        foregroundColor: ink,
        backgroundColor: panel,
        side: BorderSide(color: line),
      ),
    ),
    inputDecorationTheme: InputDecorationThemeData(
      filled: true,
      fillColor: panel,
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(8),
        borderSide: BorderSide(color: line),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(8),
        borderSide: BorderSide(color: line),
      ),
    ),
  );
}
