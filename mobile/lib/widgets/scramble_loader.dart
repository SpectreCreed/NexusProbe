import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';

/// BEUI scramble loader port — https://beui.dev/components/motion/loader
class ScrambleLoader extends StatefulWidget {
  const ScrambleLoader({
    super.key,
    this.target = 'LOADING',
    this.fontSize = 14,
    this.speed = 1.0,
    this.color,
  });

  final String target;
  final double fontSize;
  final double speed;
  final Color? color;

  static const String glyphs = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<>/*#@';

  @override
  State<ScrambleLoader> createState() => _ScrambleLoaderState();
}

class _ScrambleLoaderState extends State<ScrambleLoader> {
  static final _random = Random();
  late String _display;
  Timer? _timer;
  int _tick = 0;

  @override
  void initState() {
    super.initState();
    _display = widget.target;
    WidgetsBinding.instance.addPostFrameCallback((_) => _start());
  }

  @override
  void didUpdateWidget(covariant ScrambleLoader oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.target != widget.target ||
        oldWidget.speed != widget.speed) {
      _restart();
    }
  }

  void _restart() {
    _timer?.cancel();
    _tick = 0;
    _start();
  }

  void _start() {
    final target = widget.target.toUpperCase();
    final reduce = MediaQuery.maybeOf(context)?.disableAnimations ?? false;

    if (reduce) {
      setState(() => _display = target);
      return;
    }

    final intervalMs =
        (widget.speed / max(target.length, 1)) * 1000 * 0.55;
    _display = _frame(target, _tick);
    _timer = Timer.periodic(
      Duration(milliseconds: intervalMs.round().clamp(16, 10000)),
      (_) {
        if (!mounted) return;
        setState(() {
          _tick += 1;
          _display = _frame(target, _tick);
        });
      },
    );
  }

  String _frame(String target, int tick) {
    final total = target.length + 4;
    final reveal = tick % total;
    final buf = StringBuffer();
    for (var i = 0; i < target.length; i++) {
      if (i < reveal) {
        buf.write(target[i]);
      } else {
        buf.write(ScrambleLoader.glyphs[_random.nextInt(ScrambleLoader.glyphs.length)]);
      }
    }
    return buf.toString();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final color = widget.color ?? Theme.of(context).colorScheme.primary;
    return Semantics(
      label: 'Loading',
      liveRegion: true,
      child: Text(
        _display,
        style: TextStyle(
          fontFamily: 'monospace',
          fontWeight: FontWeight.w500,
          fontSize: widget.fontSize,
          letterSpacing: widget.fontSize * 0.2,
          color: color,
          fontFeatures: const [FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}