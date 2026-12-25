import 'package:material_ui/material_ui.dart';

/// Fonte dos títulos e botões. O texto corrido usa a Geist.
const display = 'Gabarito';

/// As cores do Cerrado, iguais às da web em `web/src/app/globals.css`. Cada uma em claro e escuro:
/// corpo do avatar, faixa do alto e destaque.
const _colors = {
  'buriti': (
    (0xff12a67c, 0xff3fd0a4),
    (0xffa6e8cf, 0xff0e3f33),
    (0xff0b6b57, 0xff5cc9ad),
  ),
  'ipe': (
    (0xfff5b301, 0xffffc933),
    (0xffffe38a, 0xff4a3700),
    (0xff7a5400, 0xfff2c14e),
  ),
  'guara': (
    (0xffee5a24, 0xffff7f50),
    (0xffffc7ae, 0xff551f0c),
    (0xffad3a10, 0xffff9c78),
  ),
  'arara': (
    (0xff1e78f0, 0xff5aa2ff),
    (0xffb3d6ff, 0xff0e2f5c),
    (0xff1459b8, 0xff86b9ff),
  ),
  'quaresmeira': (
    (0xffc93fa2, 0xffee7ccb),
    (0xfff7c3e6, 0xff4d133d),
    (0xff9c2378, 0xfff49ad6),
  ),
  'jabuticaba': (
    (0xff5b45cf, 0xff9384ff),
    (0xffcfc8fa, 0xff272057),
    (0xff4b37b3, 0xffb1a6ff),
  ),
};

/// O que o tema do Material não tem.
class Palette extends ThemeExtension<Palette> {
  const Palette({required this.coat, required this.stage});

  factory Palette.of(String color, Brightness brightness) {
    final (coat, stage, _) = _colors[color] ?? _colors['buriti']!;
    int pick((int, int) pair) =>
        brightness == Brightness.light ? pair.$1 : pair.$2;
    return Palette(coat: Color(pick(coat)), stage: Color(pick(stage)));
  }

  /// Corpo do avatar.
  final Color coat;

  /// Faixa em que ele se senta.
  final Color stage;

  @override
  Palette copyWith({Color? coat, Color? stage}) =>
      Palette(coat: coat ?? this.coat, stage: stage ?? this.stage);

  @override
  Palette lerp(Palette? other, double t) => Palette(
    coat: Color.lerp(coat, other?.coat, t)!,
    stage: Color.lerp(stage, other?.stage, t)!,
  );
}

/// Cor de destaque de uma escolha, para mostrar as que ainda não valem.
Color dephusAccent(String color, Brightness brightness) {
  final (_, _, tone) = _colors[color] ?? _colors['buriti']!;
  return Color(brightness == Brightness.light ? tone.$1 : tone.$2);
}

extension PaletteOf on BuildContext {
  Palette get palette => Theme.of(this).extension<Palette>()!;
}

final _themes = <(Brightness, String), ThemeData>{};

/// O mesmo objeto a cada pedido: um tema recriado faria a tela inteira animar a cada sincronização.
ThemeData dephusTheme(Brightness brightness, [String color = 'buriti']) =>
    _themes[(brightness, color)] ??= _build(brightness, color);

ThemeData _build(Brightness brightness, String color) {
  Color pick(int light, int dark) =>
      Color(brightness == Brightness.light ? light : dark);
  final palette = Palette.of(color, brightness);
  final page = pick(0xffffffff, 0xff141817),
      panel = pick(0xffffffff, 0xff1d2322);
  final ink = pick(0xff14201c, 0xffe9eeec),
      muted = pick(0xff55635e, 0xffa0ada8);
  final accent = dephusAccent(color, brightness),
      onAccent = pick(0xffffffff, 0xff0d1714);
  final line = Color.lerp(pick(0xffe3e6e4, 0xff2a312f), accent, 0.14)!;
  final soft = Color.lerp(page, palette.stage, 0.42)!;
  final scheme = ColorScheme(
    brightness: brightness,
    primary: accent,
    onPrimary: onAccent,
    secondaryContainer: soft,
    onSecondaryContainer: ink,
    secondary: accent,
    onSecondary: onAccent,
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
  const size = Size(64, 48);
  const label = TextStyle(
    fontFamily: display,
    fontSize: 16,
    fontWeight: FontWeight.w500,
  );
  final field = OutlineInputBorder(
    borderRadius: BorderRadius.circular(16),
    borderSide: BorderSide(color: line),
  );
  return ThemeData(
    colorScheme: scheme,
    fontFamily: 'Geist',
    extensions: [palette],
    scaffoldBackgroundColor: page,
    dividerTheme: DividerThemeData(color: line, space: 1, thickness: 1),
    appBarTheme: AppBarTheme(
      backgroundColor: palette.stage,
      foregroundColor: ink,
      centerTitle: false,
      scrolledUnderElevation: 0,
      titleTextStyle: TextStyle(
        fontFamily: display,
        fontSize: 22,
        fontWeight: FontWeight.w600,
        color: ink,
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Color.lerp(page, palette.stage, 0.36),
      indicatorColor: palette.stage,
      elevation: 0,
      labelTextStyle: WidgetStatePropertyAll(
        TextStyle(
          fontFamily: display,
          fontSize: 13,
          fontWeight: FontWeight.w500,
          color: ink,
        ),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        shape: const StadiumBorder(),
        minimumSize: size,
        textStyle: label,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        shape: const StadiumBorder(),
        minimumSize: size,
        textStyle: label,
        foregroundColor: ink,
        backgroundColor: panel,
        side: BorderSide(color: line),
      ),
    ),
    dialogTheme: DialogThemeData(
      titleTextStyle: TextStyle(
        fontFamily: display,
        fontSize: 22,
        fontWeight: FontWeight.w600,
        color: ink,
      ),
    ),
    inputDecorationTheme: InputDecorationThemeData(
      filled: true,
      fillColor: panel,
      border: field,
      enabledBorder: field,
    ),
  );
}
