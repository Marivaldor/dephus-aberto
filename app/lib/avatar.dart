/// O avatar do Dephus: o D do logotipo deitado. O contorno é o corpo, e o vão da letra é o rosto.
/// Mesmo desenho e mesmas medidas de `web/src/components/avatar.tsx`.
library;

import 'dart:async';
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import 'theme.dart';

/// O que o Dephus está fazendo agora, na expressão do avatar.
enum Mood { ready, attentive, thinking, asking, asleep }

/// A aparência escolhida pelo dono, a mesma na web.
class Look {
  const Look({
    this.color = 'buriti',
    this.eyes = 'redondos',
    this.accessory = 'nenhum',
  });

  /// Resposta de `/api/v1/avatar`. Sem ela, vale a cara padrão.
  factory Look.from(dynamic data) => data is Map
      ? Look(
          color: '${data['color']}',
          eyes: '${data['eyes']}',
          accessory: '${data['accessory']}',
        )
      : const Look();

  final String color;
  final String eyes;
  final String accessory;

  Look copyWith(String part, String value) => Look(
    color: part == 'color' ? value : color,
    eyes: part == 'eyes' ? value : eyes,
    accessory: part == 'accessory' ? value : accessory,
  );

  @override
  bool operator ==(Object other) =>
      other is Look &&
      other.color == color &&
      other.eyes == eyes &&
      other.accessory == accessory;

  @override
  int get hashCode => Object.hash(color, eyes, accessory);
}

class Avatar extends StatefulWidget {
  const Avatar({
    super.key,
    required this.look,
    required this.width,
    this.mood = Mood.ready,
  });

  /// Altura para cada unidade de largura. A base é reta e fica rente à borda de baixo.
  static const ratio = 128 / 144;

  final Look look;
  final double width;
  final Mood mood;

  @override
  State<Avatar> createState() => _AvatarState();
}

class _AvatarState extends State<Avatar> with TickerProviderStateMixin {
  late final _blink = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 240),
  );
  late final _loop = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1800),
  );
  Timer? _next;
  bool _still = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _still = MediaQuery.disableAnimationsOf(context);
    _play();
  }

  @override
  void didUpdateWidget(Avatar old) {
    super.didUpdateWidget(old);
    if (old.mood != widget.mood) _play();
  }

  /// Parado, ele só pisca de vez em quando. O movimento contínuo é do trabalho em andamento.
  void _play() {
    _next?.cancel();
    _loop
      ..stop()
      ..value = 0;
    if (_still) return;
    switch (widget.mood) {
      case Mood.thinking:
        unawaited(_loop.repeat());
      case Mood.asking:
        unawaited(_loop.forward());
      case Mood.asleep:
        return;
      case Mood.ready || Mood.attentive:
        _wait();
    }
  }

  void _wait() => _next = Timer(const Duration(seconds: 5), () {
    unawaited(_blink.forward(from: 0));
    _wait();
  });

  @override
  void dispose() {
    _next?.cancel();
    _blink.dispose();
    _loop.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final brightness = Theme.of(context).brightness;
    return ExcludeSemantics(
      child: RepaintBoundary(
        child: CustomPaint(
          size: Size(widget.width, widget.width * Avatar.ratio),
          painter: _Painter(
            look: widget.look,
            mood: widget.mood,
            coat: Palette.of(widget.look.color, brightness).coat,
            band: dephusAccent(widget.look.color, brightness),
            ink: Theme.of(context).colorScheme.onSurface,
            blink: _blink,
            loop: _loop,
          ),
        ),
      ),
    );
  }
}

const _face = Color(0xfffffdf6);
const _dark = Color(0xff14201c);

class _Painter extends CustomPainter {
  _Painter({
    required this.look,
    required this.mood,
    required this.coat,
    required this.band,
    required this.ink,
    required this.blink,
    required this.loop,
  }) : super(repaint: Listenable.merge([blink, loop]));

  final Look look;
  final Mood mood;
  final Color coat;
  final Color band;
  final Color ink;
  final Animation<double> blink;
  final Animation<double> loop;

  static Paint _line(Color color, double width) => Paint()
    ..color = color
    ..style = PaintingStyle.stroke
    ..strokeWidth = width
    ..strokeCap = StrokeCap.round;

  @override
  void paint(Canvas canvas, Size size) {
    canvas
      ..save()
      ..scale(size.width / 144)
      ..translate(12, 18);
    final turn = loop.value * 2 * pi;
    if (mood == Mood.thinking) {
      // Trabalha: o corpo cede um pouco, sem sair do lugar.
      final press = 0.0175 * (1 - cos(turn * 2));
      canvas
        ..translate(60, 110)
        ..scale(1 + press / 2, 1 - press)
        ..translate(-60, -110);
    }
    _arms(canvas, turn);
    final body = Paint()..color = coat;
    canvas
      ..drawPath(_letter(14, 106, 56, 110, 46, 6), body)
      ..drawPath(_letter(29, 91, 58, 95, 31, 7), Paint()..color = _face);
    _eyes(canvas, turn);
    _mouth(canvas);
    _accessory(canvas);
    if (mood == Mood.asleep) {
      final text = TextPainter(
        text: TextSpan(
          text: 'z',
          style: TextStyle(
            fontFamily: display,
            fontSize: 24,
            fontWeight: FontWeight.w700,
            color: ink,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      text
        ..paint(canvas, const Offset(104, -12))
        ..dispose();
    }
    canvas.restore();
  }

  /// O D deitado: arco em cima, base reta com os cantos arredondados.
  static Path _letter(
    double left,
    double right,
    double shoulder,
    double bottom,
    double arc,
    double corner,
  ) => Path()
    ..moveTo(left, bottom - corner)
    ..lineTo(left, shoulder)
    ..arcToPoint(Offset(right, shoulder), radius: Radius.circular(arc))
    ..lineTo(right, bottom - corner)
    ..quadraticBezierTo(right, bottom, right - corner, bottom)
    ..lineTo(left + corner, bottom)
    ..quadraticBezierTo(left, bottom, left, bottom - corner)
    ..close();

  void _arms(Canvas canvas, double turn) {
    final body = Paint()..color = coat;
    void side(double x, double angle) {
      canvas
        ..save()
        ..translate(x, 88)
        ..rotate(angle)
        ..drawOval(const Rect.fromLTRB(-9, -13, 9, 13), body)
        ..restore();
    }

    side(7, 0.31);
    if (mood != Mood.asking) return side(113, -0.31);
    canvas
      ..save()
      ..translate(105.5, 86)
      ..rotate(0.16 + 0.15 * (1 - cos(turn * 2)))
      ..drawRRect(
        RRect.fromLTRBR(-8.5, -52, 8.5, 6, const Radius.circular(8.5)),
        body,
      )
      ..restore();
  }

  void _eyes(Canvas canvas, double turn) {
    final fill = Paint()..color = _dark;
    final look = switch (mood) {
      Mood.thinking => Offset(-5 * cos(turn), -4),
      Mood.attentive => const Offset(0, 6),
      _ => Offset.zero,
    };
    final open = mood == Mood.asleep ? 1.0 : 1 - 0.92 * sin(blink.value * pi);
    for (final x in const [47.0, 73.0]) {
      canvas
        ..save()
        ..translate(x + look.dx, 61 + look.dy)
        ..scale(1, open);
      if (mood == Mood.asleep) {
        canvas.drawPath(
          Path()
            ..moveTo(-6, 0)
            ..relativeQuadraticBezierTo(6, 6, 12, 0),
          _line(_dark, 3.4),
        );
      } else {
        switch (this.look.eyes) {
          case 'pontinhos':
            canvas.drawOval(const Rect.fromLTRB(-4, -6.5, 4, 6.5), fill);
          case 'risonhos':
            canvas.drawPath(
              Path()
                ..moveTo(-7, 3)
                ..relativeQuadraticBezierTo(7, -10, 14, 0),
              _line(_dark, 4),
            );
          default:
            canvas
              ..drawCircle(Offset.zero, 8.5, fill)
              ..drawCircle(const Offset(2.8, -3), 2.7, Paint()..color = _face);
        }
      }
      canvas.restore();
    }
  }

  void _mouth(Canvas canvas) {
    final path = switch (mood) {
      Mood.thinking =>
        Path()
          ..moveTo(56, 80)
          ..lineTo(64, 80),
      Mood.asleep =>
        Path()
          ..moveTo(57, 80)
          ..lineTo(63, 80),
      _ =>
        Path()
          ..moveTo(53, 77)
          ..relativeQuadraticBezierTo(7, 7, 14, 0),
    };
    canvas.drawPath(path, _line(_dark, 3.4));
  }

  void _accessory(Canvas canvas) {
    switch (look.accessory) {
      case 'broto':
        canvas
          ..drawPath(
            Path()
              ..moveTo(60, 12)
              ..quadraticBezierTo(61, 4, 59, -3),
            _line(const Color(0xff3b7a33), 4),
          )
          ..drawPath(
            Path()
              ..moveTo(59, -2)
              ..cubicTo(48, -1, 42, -7, 41, -15)
              ..cubicTo(52, -17, 59, -12, 59, -2)
              ..close(),
            Paint()..color = const Color(0xff5fae45),
          )
          ..drawPath(
            Path()
              ..moveTo(59, -2)
              ..relativeCubicTo(0, -9, 7, -15, 18, -14)
              ..cubicTo(77, -6, 70, 0, 59, -2)
              ..close(),
            Paint()..color = const Color(0xff7cc75c),
          );
      case 'oculos':
        final wire = _line(_dark, 3.4);
        canvas
          ..drawCircle(const Offset(46, 61), 12.5, wire)
          ..drawCircle(const Offset(74, 61), 12.5, wire)
          ..drawLine(const Offset(58.5, 60), const Offset(61.5, 60), wire)
          ..drawLine(const Offset(33.5, 59), const Offset(15, 55), wire)
          ..drawLine(const Offset(86.5, 59), const Offset(105, 55), wire);
      case 'fones':
        const round = Radius.circular(8);
        final pad = Paint()..color = _dark;
        canvas
          ..drawPath(
            Path()
              ..moveTo(13, 60)
              ..arcToPoint(
                const Offset(107, 60),
                radius: const Radius.circular(47),
              ),
            _line(_dark, 6)..strokeCap = StrokeCap.butt,
          )
          ..drawRRect(RRect.fromLTRBR(3, 50, 20, 80, round), pad)
          ..drawRRect(RRect.fromLTRBR(100, 50, 117, 80, round), pad);
      case 'chapeu':
        canvas
          ..drawPath(
            Path()
              ..moveTo(36, 24)
              ..cubicTo(36, -4, 42, -12, 60, -12)
              ..relativeCubicTo(18, 0, 24, 8, 24, 36)
              ..close(),
            Paint()..color = const Color(0xffdca94f),
          )
          ..drawPath(
            Path()
              ..moveTo(35.5, 15)
              ..relativeQuadraticBezierTo(24.5, 6, 49, 0)
              ..lineTo(84.5, 26)
              ..lineTo(35.5, 26)
              ..close(),
            Paint()..color = band,
          )
          ..drawOval(
            const Rect.fromLTRB(8, 18, 112, 34),
            Paint()..color = const Color(0xffedc06b),
          );
    }
  }

  @override
  bool shouldRepaint(_Painter old) =>
      old.look != look ||
      old.mood != mood ||
      old.coat != coat ||
      old.ink != ink;
}
