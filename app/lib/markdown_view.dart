/// Mostra o Markdown das respostas. Imagens não são carregadas, e todo link mostra o endereço,
/// porque o texto vem de um modelo e pode citar conteúdo de terceiros.
library;

import 'package:markdown/markdown.dart' as md;
import 'package:material_ui/material_ui.dart';

class MarkdownView extends StatelessWidget {
  const MarkdownView(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final document = md.Document(
      extensionSet: md.ExtensionSet.gitHubFlavored,
      encodeHtml: false,
    );
    return _Blocks(document.parse(text));
  }
}

const _blocks = {
  'p',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'ul',
  'ol',
  'pre',
  'blockquote',
  'table',
  'hr',
};

class _Blocks extends StatelessWidget {
  const _Blocks(this.nodes);

  final List<md.Node> nodes;

  @override
  Widget build(BuildContext context) {
    final children = <Widget>[], loose = <md.Node>[];
    void flush() {
      if (loose.isEmpty) return;
      children.add(_Line([...loose]));
      loose.clear();
    }

    for (final node in nodes) {
      if (node is md.Element && _blocks.contains(node.tag)) {
        flush();
        children.add(_block(context, node));
      } else if (node.textContent.trim().isNotEmpty || loose.isNotEmpty) {
        loose.add(node); // item de lista sem parágrafo
      }
    }
    flush();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 10,
      children: children,
    );
  }

  Widget _block(BuildContext context, md.Element node) {
    final colors = Theme.of(context).colorScheme,
        children = node.children ?? const [];
    switch (node.tag) {
      case 'h1' || 'h2' || 'h3' || 'h4' || 'h5' || 'h6':
        return Semantics(
          header: true,
          child: _Line(
            children,
            style: TextStyle(
              fontSize: node.tag == 'h1' ? 18 : 16,
              fontWeight: FontWeight.w600,
            ),
          ),
        );
      case 'ul' || 'ol':
        final first = int.tryParse(node.attributes['start'] ?? '') ?? 1;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 6,
          children: [
            for (final (index, item) in children.indexed)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 8,
                children: [
                  Text(node.tag == 'ol' ? '${first + index}.' : '•'),
                  Expanded(
                    child: _Blocks((item as md.Element).children ?? const []),
                  ),
                ],
              ),
          ],
        );
      case 'pre':
        return Container(
          width: double.infinity,
          decoration: BoxDecoration(
            color: colors.surfaceContainer,
            border: Border.all(color: colors.outline),
            borderRadius: BorderRadius.circular(8),
          ),
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.all(10),
            child: Text(
              node.textContent.trimRight(),
              style: const TextStyle(fontFamily: 'monospace', fontSize: 13),
            ),
          ),
        );
      case 'blockquote':
        return Container(
          padding: const EdgeInsets.only(left: 12),
          decoration: BoxDecoration(
            border: Border(left: BorderSide(color: colors.outline, width: 2)),
          ),
          child: _Blocks(children),
        );
      case 'table':
        return _Table(node);
      case 'hr':
        return const Divider();
    }
    return _Line(children);
  }
}

class _Table extends StatelessWidget {
  const _Table(this.node);

  final md.Element node;

  @override
  Widget build(BuildContext context) {
    final rows = [
      for (final part in node.children!.cast<md.Element>())
        for (final row in part.children!.cast<md.Element>())
          (part.tag == 'thead', row.children!),
    ];
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Table(
        defaultColumnWidth: const IntrinsicColumnWidth(),
        border: TableBorder.all(color: Theme.of(context).colorScheme.outline),
        children: [
          for (final (heading, cells) in rows)
            TableRow(
              children: [
                for (final cell in cells)
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 260),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 6,
                      ),
                      child: _Line(
                        (cell as md.Element).children ?? const [],
                        style: heading
                            ? const TextStyle(fontWeight: FontWeight.w600)
                            : null,
                      ),
                    ),
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

class _Line extends StatelessWidget {
  const _Line(this.nodes, {this.style});

  final List<md.Node> nodes;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) => Text.rich(
    TextSpan(style: style, children: [for (final node in nodes) _span(node)]),
  );

  static InlineSpan _span(md.Node node) {
    if (node is! md.Element) return TextSpan(text: node.textContent);
    final children = [
      for (final child in node.children ?? const <md.Node>[]) _span(child),
    ];
    TextSpan styled(TextStyle style) =>
        TextSpan(style: style, children: children);
    switch (node.tag) {
      case 'strong':
        return styled(const TextStyle(fontWeight: FontWeight.w600));
      case 'em':
        return styled(const TextStyle(fontStyle: FontStyle.italic));
      case 'del':
        return styled(const TextStyle(decoration: TextDecoration.lineThrough));
      case 'code':
        return TextSpan(
          text: node.textContent,
          style: const TextStyle(fontFamily: 'monospace', fontSize: 14),
        );
      case 'br':
        return const TextSpan(text: '\n');
      case 'img':
        return TextSpan(text: node.attributes['alt'] ?? '');
      case 'input':
        return TextSpan(
          text: node.attributes.containsKey('checked') ? '☑ ' : '☐ ',
        );
      case 'a':
        final address = node.attributes['href'] ?? '';
        final shown = node.textContent == address || address.isEmpty;
        return TextSpan(
          children: [
            ...children,
            if (!shown) TextSpan(text: ' ($address)'),
          ],
        );
    }
    return TextSpan(children: children);
  }
}
