import 'package:material_ui/material_ui.dart';

import '../avatar.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets.dart';

const _choices = [
  (
    'color',
    'Cor',
    {
      'buriti': 'Buriti',
      'ipe': 'Ipê',
      'guara': 'Guará',
      'arara': 'Arara',
      'quaresmeira': 'Quaresmeira',
      'jabuticaba': 'Jabuticaba',
    },
  ),
  (
    'eyes',
    'Olhos',
    {'redondos': 'Redondos', 'pontinhos': 'Pontinhos', 'risonhos': 'Risonhos'},
  ),
  (
    'accessory',
    'Acessório',
    {
      'nenhum': 'Nenhum',
      'broto': 'Broto',
      'oculos': 'Óculos',
      'fones': 'Fones',
      'chapeu': 'Chapéu',
    },
  ),
];

/// A cara do Dephus. Cada toque já vale, aqui e na web.
class LookScreen extends StatelessWidget {
  const LookScreen({super.key, required this.state});

  final AppState state;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: state,
    builder: (context, _) => Scaffold(
      body: Column(
        children: [
          StageBand(
            look: state.look,
            title: 'Aparência',
            large: true,
            leading: const BackButton(),
          ),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
              children: [
                if (state.offline)
                  const Notice('Para mudar o visual, espere a conexão voltar.'),
                for (final (part, title, options) in _choices) ...[
                  Heading(title),
                  Wrap(
                    spacing: 10,
                    runSpacing: 10,
                    children: [
                      for (final MapEntry(:key, :value) in options.entries)
                        _Choice(
                          look: state.look.copyWith(part, key),
                          label: value,
                          chosen: state.look.copyWith(part, key) == state.look,
                          onTap: state.offline
                              ? null
                              : () => attempt(
                                  context,
                                  () => state.changeLook(part, key),
                                ),
                        ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

class _Choice extends StatelessWidget {
  const _Choice({
    required this.look,
    required this.label,
    required this.chosen,
    required this.onTap,
  });

  final Look look;
  final String label;
  final bool chosen;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final brightness = Theme.of(context).brightness;
    return Semantics(
      button: true,
      selected: chosen,
      child: Material(
        color: Theme.of(context).colorScheme.surfaceContainer,
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(
            width: 2,
            color: chosen
                ? dephusAccent(look.color, brightness)
                : Theme.of(context).colorScheme.outline,
          ),
        ),
        child: InkWell(
          onTap: onTap,
          child: SizedBox(
            width: 102,
            child: Column(
              children: [
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.only(top: 12),
                  color: Palette.of(look.color, brightness).stage,
                  alignment: Alignment.bottomCenter,
                  child: Avatar(look: look, width: 72),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(
                    vertical: 8,
                    horizontal: 4,
                  ),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Text(
                      label,
                      style: const TextStyle(
                        fontFamily: display,
                        fontSize: 15,
                        fontWeight: FontWeight.w500,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
