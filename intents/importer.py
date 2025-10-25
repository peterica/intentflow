import yaml
import os
import sys
from typing import Dict, List, Any

def load_seed_data(file_path: str) -> Dict[str, Any]:
    """시드 데이터 로드"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        print(f"Error: {file_path} not found")
        sys.exit(1)
    except yaml.YAMLError as e:
        print(f"Error parsing YAML: {e}")
        sys.exit(1)

def validate_intent_data(data: Dict[str, Any]) -> bool:
    """의도 데이터 유효성 검사"""
    if "collection" not in data:
        print("Error: 'collection' field missing")
        return False
    
    if "items" not in data:
        print("Error: 'items' field missing")
        return False
    
    for i, item in enumerate(data["items"]):
        required_fields = ["intent_id", "utterances", "reply_template"]
        for field in required_fields:
            if field not in item:
                print(f"Error: Item {i} missing '{field}' field")
                return False
    
    return True

def import_to_vector_db(intents: List[Dict[str, Any]]) -> None:
    """벡터 DB에 의도 데이터 임포트 (스텁)"""
    print(f"Importing {len(intents)} intents to vector database...")
    
    for intent in intents:
        print(f"  - {intent['intent_id']}: {len(intent['utterances'])} utterances")
        # TODO: 실제 벡터 DB 임포트 로직 구현
        # 1. 각 utterance를 임베딩으로 변환
        # 2. Weaviate에 upsert
    
    print("Import completed (stub)")

def main():
    """메인 함수"""
    seed_file = "intents/seed.yaml"
    
    print("Loading seed data...")
    data = load_seed_data(seed_file)
    
    print("Validating data...")
    if not validate_intent_data(data):
        sys.exit(1)
    
    print(f"Found {len(data['items'])} intents in collection '{data['collection']}'")
    
    print("Importing to vector database...")
    import_to_vector_db(data["items"])
    
    print("Done!")

if __name__ == "__main__":
    main()
