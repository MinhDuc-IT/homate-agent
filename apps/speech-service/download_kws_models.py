"""Download the official English streaming KWS model and encode Friday."""
from pathlib import Path
from urllib.request import urlretrieve
import tarfile
import shutil

NAME = 'sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01'
DIRECTORY = Path(__file__).parent / 'models' / NAME
FILES = ['encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx',
         'decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx',
         'joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx', 'tokens.txt', 'bpe.model']


def download():
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    if not all((DIRECTORY / name).is_file() for name in FILES):
        archive = DIRECTORY / 'model.tar.bz2.part'
        urlretrieve('https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/' + NAME + '.tar.bz2', archive)
        try:
            with tarfile.open(archive) as model:
                for name in FILES:
                    member = model.getmember(NAME + '/' + name)
                    if not member.isfile(): raise ValueError('Invalid model archive')
                    with model.extractfile(member) as source, (DIRECTORY / (name + '.part')).open('wb') as target:
                        shutil.copyfileobj(source, target)
                    (DIRECTORY / (name + '.part')).replace(DIRECTORY / name)
        finally:
            archive.unlink(missing_ok=True)
    import sentencepiece as spm
    tokens = spm.SentencePieceProcessor(model_file=str(DIRECTORY / 'bpe.model')).encode('FRIDAY', out_type=str)
    allowed = {line.rsplit(' ', 1)[0] for line in (DIRECTORY / 'tokens.txt').read_text().splitlines()}
    if not tokens or any(token not in allowed or token == '<unk>' for token in tokens):
        raise ValueError('Friday tokenization is incompatible with the model')
    (DIRECTORY / 'friday.txt').write_text(' '.join(tokens) + ' @Friday\n', encoding='utf-8')


if __name__ == '__main__': download()
