import 'package:material_ui/material_ui.dart';

import '../state.dart';
import '../widgets.dart';

/// Avisos novos e o resumo do dia, o mesmo que a web mostra.
class TodayPage extends StatefulWidget {
  const TodayPage({super.key, required this.state, required this.header});

  final AppState state;

  /// O avatar, com o que espera pelo dono, e o caminho para a conversa.
  final List<Widget> header;

  @override
  State<TodayPage> createState() => _TodayPageState();
}

class _TodayPageState extends State<TodayPage> {
  /// Avisos mostrados antes do resumo, até o dono pedir todos.
  static const _few = 3;

  bool _all = false;

  AppState get state => widget.state;

  @override
  Widget build(BuildContext context) => CopyPage(
    state: state,
    path: Paths.briefing,
    header: widget.header,
    children: (data, live) => [
      ..._notices(context),
      ..._briefing(context, (data as Map)['today'] as Map?, live),
    ],
  );

  List<Widget> _notices(BuildContext context) {
    final copy = state.copies[Paths.notices];
    final unread = [
      for (final row in (copy?.data as Map?)?['items'] as List? ?? const [])
        if ((row as Map)['read_at'] == null) row,
    ];
    if (unread.isEmpty) return const [];
    return [
      const Heading('Avisos novos'),
      for (final row in _all ? unread : unread.take(_few))
        ListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(row['title'] as String),
          subtitle: Text(
            sentences([
              row['context'],
              row['body'],
              'Recebido ${formatMoment(DateTime.parse(row['delivered_at'] as String))}',
            ]),
          ),
        ),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          if (unread.length > _few && !_all)
            OutlinedButton(
              onPressed: () => setState(() => _all = true),
              child: Text('Ver os ${unread.length}'),
            ),
          OutlinedButton(
            onPressed: copy!.live
                ? () => attempt(context, () async {
                    await state.now('POST', '${Paths.notices}/read');
                    await state.load(Paths.notices);
                  })
                : null,
            child: const Text('Marcar todos como lidos'),
          ),
        ],
      ),
    ];
  }

  /// Quase todo detalhe já diz o contexto. Quando não diz, ele entra na frente.
  static String _origin(Map item) {
    final context = item['context'] as String,
        detail = item['detail'] as String;
    return detail.contains(context) ? detail : sentences([context, detail]);
  }

  List<Widget> _briefing(BuildContext context, Map? today, bool live) {
    final update = OutlinedButton(
      onPressed: live
          ? () => attempt(context, () async {
              await state.now('POST', Paths.briefing);
              await state.load(Paths.briefing);
            })
          : null,
      child: Text(today == null ? 'Preparar resumo' : 'Atualizar resumo'),
    );
    if (today == null) {
      return [
        const Heading('Resumo do dia'),
        const Muted('O resumo de hoje ainda não foi preparado.'),
        const SizedBox(height: 12),
        Align(alignment: Alignment.centerLeft, child: update),
      ];
    }
    final sections = (today['sections'] as List).cast<Map>();
    final missing = [
      for (final source in (today['sources'] as List).cast<Map>())
        if (source['state'] == 'indisponivel' ||
            source['state'] == 'desatualizada')
          '${source['label']}: ${source['detail']}',
    ];
    return [
      const Heading('Resumo do dia'),
      Muted(
        'Preparado ${formatMoment(DateTime.parse(today['generated_at'] as String))}.',
      ),
      if (sections.isEmpty)
        const Padding(
          padding: EdgeInsets.only(top: 12),
          child: Text('Nada pendente para hoje.'),
        ),
      for (final section in sections) ...[
        Heading(section['label'] as String),
        for (final item in (section['items'] as List).cast<Map>())
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(item['title'] as String),
            subtitle: Text(_origin(item)),
          ),
      ],
      if (missing.isNotEmpty) ...[
        const Heading('O que não pôde ser lido'),
        for (final text in missing) Muted(text),
      ],
      const SizedBox(height: 16),
      Align(alignment: Alignment.centerLeft, child: update),
    ];
  }
}
