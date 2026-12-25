import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../avatar.dart';
import '../state.dart';
import '../theme.dart';
import '../widgets.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.state});

  final AppState state;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  late final _server = TextEditingController(
    text: widget.state.server?.toString() ?? '',
  );
  final _email = TextEditingController();
  final _password = TextEditingController();

  @override
  void dispose() {
    for (final field in [_server, _email, _password]) {
      field.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _EntryForm(
    title: 'Entrar no Dephus',
    notice: widget.state.notice,
    button: 'Entrar',
    submit: () => widget.state.login(_server.text, _email.text, _password.text),
    fields: (submit) => [
      TextField(
        controller: _server,
        keyboardType: TextInputType.url,
        autocorrect: false,
        decoration: const InputDecoration(
          labelText: 'Endereço do seu Dephus',
          hintText: 'dephus.exemplo.com.br',
        ),
      ),
      TextField(
        controller: _email,
        keyboardType: TextInputType.emailAddress,
        autocorrect: false,
        autofillHints: const [AutofillHints.username],
        decoration: const InputDecoration(labelText: 'E-mail'),
      ),
      TextField(
        controller: _password,
        obscureText: true,
        autofillHints: const [AutofillHints.password],
        onSubmitted: (_) => submit(),
        decoration: const InputDecoration(labelText: 'Senha'),
      ),
    ],
  );
}

class CodeScreen extends StatefulWidget {
  const CodeScreen({super.key, required this.state});

  final AppState state;

  @override
  State<CodeScreen> createState() => _CodeScreenState();
}

class _CodeScreenState extends State<CodeScreen> {
  final _code = TextEditingController();

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _EntryForm(
    title: 'Segundo fator',
    button: 'Confirmar',
    submit: () => widget.state.submitCode(_code.text.trim()),
    back: widget.state.backToLogin,
    fields: (submit) => [CodeField(controller: _code, onSubmitted: submit)],
  );
}

class _EntryForm extends StatefulWidget {
  const _EntryForm({
    required this.title,
    required this.button,
    required this.submit,
    required this.fields,
    this.notice = '',
    this.back,
  });

  final String title;
  final String button;
  final String notice;
  final Future<void> Function() submit;
  final List<Widget> Function(VoidCallback submit) fields;
  final VoidCallback? back;

  @override
  State<_EntryForm> createState() => _EntryFormState();
}

class _EntryFormState extends State<_EntryForm> {
  bool _busy = false;
  String _error = '';

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _error = '';
    });
    var error = '';
    try {
      await widget.submit();
    } on ApiError catch (cause) {
      error = cause.message;
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Align(
        alignment: const Alignment(0, -0.4),
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: AutofillGroup(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 16,
                children: [
                  // Sentado na faixa da cor dele, antes mesmo de saber quem está entrando.
                  Container(
                    height: 128,
                    alignment: Alignment.bottomCenter,
                    decoration: BoxDecoration(
                      color: context.palette.stage,
                      borderRadius: BorderRadius.circular(24),
                    ),
                    child: const Avatar(look: Look(), width: 124),
                  ),
                  Text(
                    widget.title,
                    style: const TextStyle(
                      fontFamily: display,
                      fontSize: 28,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  if (widget.notice.isNotEmpty) Notice(widget.notice),
                  ...widget.fields(_submit),
                  if (_error.isNotEmpty) Notice(_error, danger: true),
                  FilledButton(
                    onPressed: _busy ? null : _submit,
                    child: Text(widget.button),
                  ),
                  if (widget.back != null)
                    TextButton(
                      onPressed: widget.back,
                      child: const Text('Voltar'),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
