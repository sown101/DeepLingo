import 'package:flutter/widgets.dart';

enum MascotState { idle, listen, happy, think, speak, sleepy }

class AppMascot extends StatelessWidget {
  const AppMascot({this.state = MascotState.idle, this.size = 40, super.key});

  final MascotState state;
  final double size;

  @override
  Widget build(BuildContext context) => Image.asset(
    'assets/tata/otter-${state.name}.png',
    width: size,
    height: size,
    fit: BoxFit.contain,
    excludeFromSemantics: true,
  );
}
